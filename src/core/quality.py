"""质量评分 — Piotroski F-Score(0-9) / DuPont ROE分解 / 盈利质量 / 财务健康

数据可用性分级：
  Level 1 (CN): price/PE/PB/ROE/eps/epsTTM → 可计算部分F-Score + DuPont简化版
  Level 2 (非CN): 完整财报(income+balance+cash flow) → 完整F-Score + DuPont

F-Score说明 (Piotroski 2000):
  0-3: 价值陷阱概率高     ← 直接过滤
  4-6: 中等质量           ← 允许但评分降低
  7-9: 高质量价值股        ← 评分加权
"""

from typing import Any

from src.config import settings


def compute_quality(row) -> dict:
    """主入口：计算一只股票的综合质量评分。返回 {f_score, dupont, earnings_quality, z_score, ...}"""

    data_level = _data_level(row)
    f_score = _piotroski_fscore(row, data_level)
    dupont = _dupont_decompose(row, data_level)
    eq = _earnings_quality(row, data_level)
    safety = _safety_checks(row, data_level)

    quality_score = _composite(f_score, dupont, eq, safety, data_level)

    return {
        "f_score": f_score,
        "f_score_detail": f_score,
        "dupont": dupont,
        "earnings_quality": eq,
        "safety": safety,
        "quality_score": quality_score,
        "data_level": data_level,
        "is_trap": f_score <= 3,       # 疑似价值陷阱
        "is_leverage_roe": dupont.get("is_leverage_roe", False),
    }


# ── Piotroski F-Score (0-9) ─────────────────────────────────────────────────

def _piotroski_fscore(row, level: int) -> int:
    """逐项计算F-Score，缺数据记0(保守)"""
    score = 0

    # Profitability (max 4)
    score += _ps_roa_positive(row)
    score += _ps_cfo_positive(row, level)
    score += _ps_roa_improving(row, level)
    score += _ps_cfo_gt_ni(row, level)

    # Leverage/Liquidity (max 3)
    score += _ps_debt_declining(row, level)
    score += _ps_current_ratio_improving(row, level)
    score += _ps_no_new_shares(row, level)

    # Operating Efficiency (max 2)
    score += _ps_gross_margin_improving(row, level)
    score += _ps_asset_turnover_improving(row, level)

    return score


def _ps_roa_positive(row) -> int:
    roe = row.get("roe")
    eps = row.get("eps")
    if roe is not None and roe > 0:
        return 1
    if eps is not None and eps > 0:
        return 1
    return 0


def _ps_cfo_positive(row, level) -> int:
    if level < 2:
        return 0
    cfo = row.get("operating_cf")
    if cfo is None:
        ratio = row.get("cfo_ni_ratio")
        return 1 if ratio is not None and ratio > 0 else 0
    return 1 if cfo is not None and cfo > 0 else 0


def _ps_roa_improving(row, level) -> int:
    if level < 2:
        return 0
    roe_cur = row.get("roe")
    roe_prev = row.get("roe_prev")
    if roe_cur is not None and roe_prev is not None and roe_cur > roe_prev:
        return 1
    return 0


def _ps_cfo_gt_ni(row, level) -> int:
    if level < 2:
        return 0
    cfo = row.get("operating_cf")
    ni = row.get("net_income")
    if cfo is None or ni is None:
        ratio = row.get("cfo_ni_ratio")
        return 1 if ratio is not None and ratio > 1 else 0
    if cfo is not None and ni is not None and cfo > ni:
        return 1
    return 0


def _ps_debt_declining(row, level) -> int:
    if level < 2:
        return 0
    dte = row.get("debt_to_equity")
    dte_prev = row.get("debt_to_equity_prev")
    if dte is not None and dte_prev is not None and dte <= dte_prev:
        return 1
    return 0


def _ps_current_ratio_improving(row, level) -> int:
    if level < 2:
        return 0
    cr = row.get("current_ratio")
    cr_prev = row.get("current_ratio_prev")
    if cr is not None and cr_prev is not None and cr >= cr_prev:
        return 1
    return 0


def _ps_no_new_shares(row, level) -> int:
    """股本未扩张（CN无此数据→保守给1）"""
    if level < 2:
        return 1
    shares = row.get("shares_outstanding")
    shares_prev = row.get("shares_outstanding_prev")
    if shares is None or shares_prev is None:
        return 1
    return 1 if shares <= shares_prev else 0


def _ps_gross_margin_improving(row, level) -> int:
    if level < 2:
        return 0
    pm = row.get("profit_margin")
    pm_prev = row.get("profit_margin_prev")
    if pm is not None and pm_prev is not None and pm >= pm_prev:
        return 1
    return 0


def _ps_asset_turnover_improving(row, level) -> int:
    if level < 2:
        return 0
    at_cur = row.get("asset_turnover")
    at_prev = row.get("asset_turnover_prev")
    if at_cur is not None and at_prev is not None and at_cur >= at_prev:
        return 1
    return 0


# ── DuPont ROE 分解 ─────────────────────────────────────────────────────────

def _dupont_decompose(row, level: int) -> dict:
    """ROE = 净利率 × 资产周转率 × 权益乘数。缺数据返回降级版。"""
    result: dict[str, Any] = {"is_leverage_roe": False, "leverage_ratio": None, "net_margin": None,
                              "asset_turnover": None, "roe_dupont": None}

    roe = row.get("roe")
    if not roe:
        return result

    result["roe"] = roe

    if level >= 2:
        pm = row.get("profit_margin")
        at = row.get("asset_turnover")
        em = row.get("equity_multiplier") or (1 + (row.get("debt_to_equity") or 0) / 100) if row.get("debt_to_equity") else None

        if pm and at:
            result["net_margin"] = pm
            result["asset_turnover"] = at
            result["equity_multiplier"] = em
            result["roe_dupont"] = round((pm / 100) * at * (em or 1) * 100, 2)
            result["is_leverage_roe"] = em is not None and em > 5
            return result

    dte = row.get("debt_to_equity")
    em_direct = row.get("equity_multiplier")
    if em_direct is not None:
        result["equity_multiplier"] = em_direct
        result["is_leverage_roe"] = em_direct > settings.LEVERAGE_MULTIPLIER_MAX
    elif dte is not None:
        result["equity_multiplier"] = 1 + dte / 100
        result["is_leverage_roe"] = result["equity_multiplier"] > settings.LEVERAGE_MULTIPLIER_MAX

    return result


# ── 盈利质量 ─────────────────────────────────────────────────────────────────

def _earnings_quality(row, level: int) -> dict:
    result = {"score": 50.0, "cfo_ni_ratio": None, "accruals_pct": None}

    # 优先使用直接提供的 CFO/NI 比值（cn baostock 深度补填）
    provided = row.get("cfo_ni_ratio")
    if provided is not None:
        result["cfo_ni_ratio"] = round(provided, 2)
        result["score"] = min(100, max(0, provided * 80))

    if level >= 2:
        cfo = row.get("operating_cf")
        ni = row.get("net_income")
        if cfo and ni and ni > 0:
            ratio = cfo / ni
            result["cfo_ni_ratio"] = round(ratio, 2)
            result["score"] = min(100, max(0, ratio * 80))
        ta = row.get("total_assets")
        if cfo and ni and ta and ta > 0:
            result["accruals_pct"] = round((ni - cfo) / ta * 100, 2)

    return result


# ── 安全检测 ─────────────────────────────────────────────────────────────────

def _safety_checks(row, level: int) -> dict:
    issues = []
    score = 100.0

    # 股息可持续性
    dy = row.get("div_yield") or 0
    if dy > 8:
        issues.append("股息>8%_(可能不可持续)")
        score -= 20

    # 下跌飞刀检测
    low_52w = row.get("low_52w")
    price = row.get("price")
    if low_52w and price and low_52w > 0:
        pct_above_low = (price / low_52w - 1) * 100
        if pct_above_low < 5:
            issues.append("距52周低点<5%_(下跌飞刀风险)")
            score -= 15

    # 收入增长
    rg = row.get("revenue_growth")
    if rg is not None and rg < -10:
        issues.append(f"收入负增长_{rg:.1f}%")
        score -= 10

    if level >= 2:
        dte = row.get("debt_to_equity")
        if dte is not None and dte > 300:
            issues.append(f"高杠杆_D/E={dte:.0f}%")
            score -= 20
        cr = row.get("current_ratio")
        if cr is not None and cr < 1.0:
            score -= 10

    return {"score": max(0, score), "issues": issues}


# ── 综合 ────────────────────────────────────────────────────────────────────

def _composite(f_score, dupont, eq, safety, level: int) -> float:
    """综合质量分 0-100。
    Level 2: F-Score(40) + 盈利质量(30) + 杜邦(10) + 安全(20)
    Level 1: F-Score(60) + 杜邦(10) + 安全(30)"""
    if level >= 2:
        f_bonus = (max(0, f_score - 3) / 6) * 40 if f_score > 3 else f_score / 3 * 10
        eq_bonus = eq.get("score", 50) * 0.30
        dupont_penalty = -25 if dupont.get("is_leverage_roe") else 0
        safety = safety.get("score", 100) * 0.20
        return min(100, max(0, f_bonus + eq_bonus + dupont_penalty + safety))
    else:
        f_bonus = (max(0, f_score - 3) / 3) * 50 if f_score > 3 else f_score / 3 * 10
        safety = safety.get("score", 100) * 0.30
        dupont_penalty = -20 if dupont.get("is_leverage_roe") else 0
        return min(100, max(0, f_bonus + safety + dupont_penalty))


# ── 辅助 ─────────────────────────────────────────────────────────────────────

def _data_level(row) -> int:
    """判断数据丰富度: 1=基础(无财报), 2=完整(有财报/深度补填)"""
    if row.get("operating_cf") is not None:
        return 2
    if row.get("total_assets") is not None and row.get("net_income") is not None:
        return 2
    if row.get("cfo_ni_ratio") is not None or row.get("equity_multiplier") is not None:
        return 2
    if row.get("avg_eps") is not None and row.get("eps_cagr5") is not None:
        return 2
    return 1
