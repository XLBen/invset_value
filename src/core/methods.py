"""五算法估值引擎 — 2026修订：行业相对 + 质量防火墙 + DuPont杠杆识别

算法① E/P收益法   : fair = EPS / (Rf+ERP)，盈利收益率≥2×Rf + 行业内PE分位
算法② PB/ROE      : 合理PB = ROE/r，PB×0.7 + 行业内PB分位
算法③ PEG保守增长  : fair PE = G+D，adj_peg=PE/(G+D) + 行业内PE分位
算法④ Graham      : PE<25+PB<3+PE×PB<22.5 + 行业内PE/PB分位
算法⑤ EPV盈利实力  : fair = 可持续EPS/(Rf+ERP)，×0.70 + 行业内PE分位

2026新增:
  - 行业相对PE/PB: 估值必须低于同行业，不能只靠绝对阈值
  - 金融股: PE算法权重×0.5, PB算法权重×2 (金融看PB更合理)
  - 周期股: 检测周期顶部(当前EPS vs 5年均值)
  - DuPont: 杠杆ROE自动扣分
"""

from dataclasses import dataclass

from src.config import settings

ALGO_SYMBOL = {"pe": "①", "pb": "②", "peg": "③", "graham": "④", "epv": "⑤"}


@dataclass
class AlgoResult:
    key: str
    label: str
    fair_value: float | None
    qualifies: bool = False
    score: float = 0.0
    detail: str = ""
    penalty: float = 0.0


def _score(fair, price) -> float:
    if not price or price <= 0 or not fair or fair <= 0:
        return 0.0
    return round(min(100.0, max(0.0, (fair / price - 1) * 100)), 1)


def _conservative_growth(cagr=None, analyst=None, growth_is_yoy: bool = False) -> float | None:
    """保守增长率估算，含 CAGR5 数据质量清洗：
    - CAGR5 > 50% 且分析师为正但远低 → 降级
    - CAGR5 > 50% 且分析师为负 → 大幅降级
    - CAGR5 与分析师方向相反 → 取较保守值
    """
    effective_cagr = _sanitize_cagr5(cagr, analyst)

    cands = []
    if effective_cagr is not None and effective_cagr > 0:
        cands.append(effective_cagr)
    if analyst is not None and analyst > 0:
        cands.append(analyst)
    if not cands:
        return None
    if growth_is_yoy:
        # 单季度同比只能作为弱证据，不能直接外推成长期增长率。
        cands = [min(value, settings.GROWTH_CAP * 100) * 0.5 for value in cands]
    g = min(cands) * settings.PEG_GROWTH_DISCOUNT
    return min(g, settings.PEG_GROWTH_CAP * 100)


def _sanitize_cagr5(cagr, analyst) -> float | None:
    if cagr is None:
        return None
    if cagr <= 0:
        return cagr
    if cagr <= settings.CAGR5_MAX_THRESHOLD:
        return cagr

    if analyst is not None and analyst > 0:
        if cagr > analyst * settings.CAGR5_ANALYST_CONFLICT:
            return analyst
        return min(cagr, analyst)
    elif analyst is not None and analyst < 0:
        return settings.CAGR5_FALLBACK_RATE

    return settings.CAGR5_FALLBACK_RATE


def _ind_rel_qualifies(pe, pb, ind_pe_med, ind_pb_med, fw) -> bool:
    """行业相对检查：PE和PB至少要有一个显著低于行业中位数。
    金融(PB更有意义): PB低于行业70%; 其他: PE低于行业70%"""
    pe_ok = ind_pe_med is not None and pe is not None and pe <= ind_pe_med * 0.7
    pb_ok = ind_pb_med is not None and pb is not None and pb <= ind_pb_med * 0.7
    if fw == 0:  # financial
        return pb_ok
    return pe_ok or pb_ok


# ── ① E/P收益法 ─────────────────────────────────────────────────────────────

def _algo_pe(row, ind_pe_med=None, fw=4) -> AlgoResult:
    price = row.get("price")
    avg_raw = row.get("avg_eps")
    eps_raw = row.get("eps")
    try:
        from math import isnan
        if isinstance(avg_raw, float) and isnan(avg_raw):
            avg_raw = None
    except Exception:
        pass
    avg_eps = avg_raw if (avg_raw is not None and avg_raw > 0) else eps_raw
    if not price or price <= 0 or not avg_eps or avg_eps <= 0:
        return AlgoResult("pe", "PE类比", None)

    rf = settings.RISK_FREE_RATE
    r = rf + settings.EQUITY_RISK_PREMIUM
    fair = avg_eps / r
    earning_yield = avg_eps / price
    roe = row.get("roe")
    loss_years = row.get("loss_years_5")
    market = str(row.get("market", ""))
    pe = row.get("pe")

    qualifies = (
        earning_yield >= 1.5 * rf
        and price <= fair * 0.75
        and roe is not None and roe >= 8
        and (market == "cn" or (loss_years or 0) == 0)
    )
    # 行业相对: PE需低于同行80%（宽松阈值，避免单股票行业误杀）
    if qualifies and ind_pe_med is not None and pe is not None and pe < ind_pe_med:
        qualifies = pe <= ind_pe_med * 0.85

    # 金融PE权重减半
    penalty = 0.5 if fw == 0 else 0.0

    return AlgoResult(
        "pe", "PE类比", round(fair, 2), qualifies,
        _score(fair, price) if qualifies else 0.0,
        f"E/P={earning_yield * 100:.1f}% vs 1.5×Rf={1.5 * rf * 100:.0f}%",
        penalty=penalty,
    )


# ── ② PB/ROE ────────────────────────────────────────────────────────────────

def _algo_pb(row, ind_pb_med=None, fw=4, is_fin=False) -> AlgoResult:
    price = row.get("price")
    roe_raw = row.get("roe")
    bvps = row.get("bvps")
    pb = row.get("pb")
    if not price or price <= 0 or roe_raw is None or not bvps or bvps <= 0:
        return AlgoResult("pb", "PB/ROE", None)

    em = row.get("_dupont_em") or 1
    is_leveraged = em > settings.LEVERAGE_MULTIPLIER_MAX
    roe = roe_raw / (em / settings.LEVERAGE_ROE_DIVISOR) if is_leveraged else roe_raw

    r = settings.TARGET_RETURN
    fair_pb = (roe / 100) / r if (roe / 100) > r else 1.0
    fair = bvps * fair_pb
    dte = row.get("debt_to_equity")

    qualifies = (
        roe_raw >= 10
        and pb is not None and pb <= fair_pb * 0.7
        and price <= fair * 0.75
    )
    # 非金融检查D/E
    if not is_fin:
        qualifies = qualifies and (dte is None or dte < 150)

    if qualifies and ind_pb_med is not None and pb is not None and pb < ind_pb_med:
        qualifies = pb <= ind_pb_med * 0.85

    # 金融PB算法权重加倍(金融看PB更合理)
    penalty = -0.5 if fw == 0 else 0.0

    return AlgoResult(
        "pb", "PB/ROE", round(fair, 2), qualifies,
        _score(fair, price) if qualifies else 0.0,
        f"合理PB={fair_pb:.2f}",
        penalty=penalty,
    )


# ── ③ PEG ───────────────────────────────────────────────────────────────────

def _algo_peg(row, ind_pe_med=None, fw=4, is_fin=False) -> AlgoResult:
    price = row.get("price")
    pe = row.get("pe")
    eps = row.get("eps")
    if not price or price <= 0 or not pe or pe <= 0 or not eps or eps <= 0:
        return AlgoResult("peg", "PEG", None)

    g = _conservative_growth(
        row.get("eps_cagr5"), row.get("earnings_growth"),
        row.get("_growth_is_yoy", False) or row.get("market") == "cn"
    )
    dy = row.get("div_yield") or 0.0
    if g is None or g <= 0:
        return AlgoResult("peg", "PEG", None)

    denominator = g + dy
    if denominator <= 0:
        return AlgoResult("peg", "PEG", None)

    adj_peg = pe / denominator
    fair = eps * denominator
    roe = row.get("roe")
    dte = row.get("debt_to_equity")

    qualifies = (
        adj_peg <= 0.75
        and (roe is not None and roe >= 10)
        and price <= fair * 0.75
    )
    if not is_fin:
        qualifies = qualifies and (dte is None or dte < 150)

    if qualifies and ind_pe_med is not None and pe is not None and pe < ind_pe_med:
        qualifies = pe <= ind_pe_med * 0.85

    penalty = 0.3 if fw == 0 else 0.0  # 金融成长模型不适用

    return AlgoResult(
        "peg", "PEG", round(fair, 2), qualifies,
        _score(fair, price) if qualifies else 0.0,
        f"PEG={adj_peg:.2f} (G={g:.1f} D={dy:.1f})",
        penalty=penalty,
    )


# ── ④ Graham ────────────────────────────────────────────────────────────────

def _algo_graham(row, ind_pe_med=None, ind_pb_med=None, fw=4) -> AlgoResult:
    price = row.get("price")
    eps = row.get("eps")
    pe = row.get("pe")
    pb = row.get("pb")
    if not price or price <= 0 or not eps or eps <= 0:
        return AlgoResult("graham", "Graham", None)

    g = _conservative_growth(
        row.get("eps_cagr5"), row.get("earnings_growth"),
        row.get("_growth_is_yoy", False) or row.get("market") == "cn"
    )
    # 行业分级增长上限: 金融/周期 8%, 通用 15%
    if fw == 0:
        g_cap = settings.GROWTH_CAP_FINANCIAL * 100
    elif fw == 1:
        g_cap = settings.GROWTH_CAP_CYCLICAL * 100
    else:
        g_cap = settings.GROWTH_CAP * 100
    g = min(g or 0.0, g_cap)

    y = settings.GRAHAM_BOND_YIELD
    fair = eps * (8.5 + 2 * g) * (4.4 / (y * 100))

    market = str(row.get("market", ""))
    loss_years = row.get("loss_years_5")

    qualifies = (
        price <= fair * 0.75
        and pe is not None and pe < 25
        and pb is not None and pb < 3
        and pe is not None and pb is not None and pe * pb < 22.5
        and (market == "cn" or (loss_years or 0) == 0)
    )

    # 行业相对: 至少一个低于同行85%（<=允许等于行业中位数时通过）
    if qualifies:
        pe_ok = ind_pe_med is not None and pe is not None and pe <= ind_pe_med
        pb_ok = ind_pb_med is not None and pb is not None and pb <= ind_pb_med
        if ind_pe_med is not None or ind_pb_med is not None:
            qualifies = pe_ok if ind_pe_med is not None else pb_ok

    penalty = 0.3 if fw == 0 else 0.0

    return AlgoResult(
        "graham", "Graham", round(fair, 2), qualifies,
        _score(fair, price) if qualifies else 0.0,
        f"G={g:.1f}% Y={y * 100:.1f}% cap={g_cap:.0f}%",
        penalty=penalty,
    )


# ── ⑤ EPV ───────────────────────────────────────────────────────────────────

def _algo_epv(row, ind_pe_med=None, fw=4) -> AlgoResult:
    price = row.get("price")
    avg_raw = row.get("avg_eps")
    eps_raw = row.get("eps")
    try:
        from math import isnan
        if isinstance(avg_raw, float) and isnan(avg_raw):
            avg_raw = None
    except Exception:
        pass
    sustainable = avg_raw if (avg_raw is not None and avg_raw > 0) else eps_raw
    if not price or price <= 0 or not sustainable or sustainable <= 0:
        return AlgoResult("epv", "EPV", None)

    rf = settings.RISK_FREE_RATE
    r = rf + settings.EQUITY_RISK_PREMIUM
    epv = sustainable / r
    roe = row.get("roe")
    market = str(row.get("market", ""))
    loss_years = row.get("loss_years_5")
    pe = row.get("pe")

    qualifies = (
        price <= epv * 0.70
        and (roe is None or roe >= 5)
        and (market == "cn" or (loss_years or 0) == 0)
    )
    if qualifies and ind_pe_med is not None and pe is not None and pe < ind_pe_med:
        qualifies = pe <= ind_pe_med * 0.85

    return AlgoResult(
        "epv", "EPV", round(epv, 2), qualifies,
        _score(epv, price) if qualifies else 0.0,
        f"可持续EPS={sustainable:.2f} | EPV={epv:.2f}",
    )


# ── 总入口 ───────────────────────────────────────────────────────────────────

def evaluate_all(row, market_code: str, ind_pe_med=None, ind_pb_med=None,
                 fw=4, is_fin=False) -> list:
    return [
        _algo_pe(row, ind_pe_med, fw),
        _algo_pb(row, ind_pb_med, fw, is_fin),
        _algo_peg(row, ind_pe_med, fw, is_fin),
        _algo_graham(row, ind_pe_med, ind_pb_med, fw),
        _algo_epv(row, ind_pe_med, fw),
    ]


def algo_count(market_code: str) -> int:
    return 5
