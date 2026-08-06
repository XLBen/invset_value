"""多因子精排引擎 — Phase 2: 8 维度因子打分（满分 100）

因子体系（权重可在 settings.FACTOR_WEIGHTS 调整，默认 = 各因子分值上限）：
  ① 估值折价 (25)   PE/PB 相对行业中位数折扣 → 保留价值核心
  ② 盈利质量 (20)   F-Score + CFO/NI + DuPont 杠杆检测 → 过滤价值陷阱
  ③ FCF 收益率 (15)  (OCF-CAPEX)/市值 → 现金不说谎
  ④ 盈利能力 (12)   ROE(去杠杆) + 净利率 → 奖励真赚钱
  ⑤ 成长合理性 (10) 正增长 + 低 PEG + CAGR5 异常惩罚 → 杀掉虚假增长
  ⑥ 价格动量 (8)   距 52 周低点距离 → 避开坠落飞刀
  ⑦ 财务安全 (7)   低负债 + 流动比率 + 股息合理 → 安全边际
  ⑧ 资本配置 (3)   回购收益率 + 股息率 → 管理层纪律
"""

import pandas as pd

from src.config import settings

# 各因子当前实现的分值上限（也是默认权重）。
# 权重缩放：factor_score = raw × (weight / DEFAULT_FACTOR_MAX[k])，默认权重时不变。
DEFAULT_FACTOR_MAX = {
    "valuation": 25.0,
    "quality": 20.0,
    "fcf": 15.0,
    "profitability": 12.0,
    "growth": 10.0,
    "momentum": 8.0,
    "safety": 7.0,
    "capital": 3.0,
}


def compute_factor_scores(row, pe_med, pb_med, weights: dict | None = None) -> dict:
    """主入口：对单只股票进行 8 因子打分。返回 {total, factors: {...}}

    weights: 各因子权重（满分体系）。None → 使用默认上限（等价 v1 行为）。
    """

    factors = {}

    factors["valuation"] = _f_valuation(row, pe_med, pb_med)
    factors["quality"] = _f_quality(row)
    factors["fcf"] = _f_fcf_yield(row)
    factors["profitability"] = _f_profitability(row)
    factors["growth"] = _f_growth_sanity(row)
    factors["momentum"] = _f_momentum(row)
    factors["safety"] = _f_safety(row)
    factors["capital"] = _f_capital_allocation(row)

    w = weights or DEFAULT_FACTOR_MAX
    scaled = {
        k: v * (w.get(k, DEFAULT_FACTOR_MAX[k]) / DEFAULT_FACTOR_MAX[k])
        for k, v in factors.items()
    }

    total = round(sum(scaled.values()), 1)

    return {
        "total": total,
        "factors": scaled,
    }


def compute_batch(stocks: list, pe_med, pb_med, weights: dict | None = None) -> list:
    """批量打分，返回带 factor_score 和 factor_detail 的 stock 列表"""
    results = []
    for stock in stocks:
        f = compute_factor_scores(stock, pe_med, pb_med, weights)
        stock["factor_score"] = f["total"]
        stock["factor_detail"] = f["factors"]
        results.append(stock)
    return results


# ── ① 估值折价 (0-25) ────────────────────────────────────────────────────────

def _f_valuation(row, pe_med, pb_med) -> float:
    score = 0.0
    industry = row.get("industry", "Other")
    pe = row.get("pe")
    pb = row.get("pb")

    if pe and pd.notna(pe) and pe > 0 and industry in pe_med.index:
        ind_pe = pe_med[industry]
        if ind_pe > 0:
            discount = (ind_pe - pe) / ind_pe
            score += max(0, min(15, discount * 15))

    if pb and pd.notna(pb) and pb > 0 and industry in pb_med.index:
        ind_pb = pb_med[industry]
        if ind_pb > 0:
            discount = (ind_pb - pb) / ind_pb
            score += max(0, min(10, discount * 10))

    return score


# ── ② 盈利质量 (0-20) ────────────────────────────────────────────────────────

def _f_quality(row) -> float:
    score = 0.0
    f_score = row.get("_f_score") or 0
    data_level = row.get("_data_level") or 1

    if data_level >= 2:
        if f_score >= 7:
            score += 12
        elif f_score >= 5:
            score += 9
        elif f_score >= 4:
            score += 6
        elif f_score >= 2:
            score += 3
    else:
        if f_score >= 5:
            score += 6
        elif f_score >= 3:
            score += 4
        elif f_score >= 1:
            score += 2

    cfo = row.get("operating_cf")
    ni = row.get("net_income")
    if cfo and ni and ni > 0:
        ratio = cfo / ni
        if ratio >= 1.2:
            score += 8
        elif ratio >= 1.0:
            score += 6
        elif ratio >= 0.8:
            score += 4
        elif ratio > 0:
            score += 2

    if row.get("_is_leverage_roe"):
        score = score * 0.6

    return score


# ── ③ FCF 收益率 (0-15) ──────────────────────────────────────────────────────

def _f_fcf_yield(row) -> float:
    ocf = row.get("operating_cf")
    capex = row.get("capital_expenditure")
    market_cap = row.get("market_cap")

    if not ocf or not market_cap or market_cap <= 0:
        return 3.0

    if capex is not None:
        fcf = ocf + capex if capex < 0 else ocf - capex
    else:
        fcf = ocf * 0.6

    if fcf <= 0:
        return 0.0

    yield_pct = (fcf / market_cap) * 100

    if yield_pct >= 15:
        return 15.0
    elif yield_pct >= 10:
        return 12.0
    elif yield_pct >= 7:
        return 9.0
    elif yield_pct >= 5:
        return 6.0
    elif yield_pct >= 3:
        return 3.0
    else:
        return max(0, yield_pct)


# ── ④ 盈利能力 (0-12) ───────────────────────────────────────────────────────

def _f_profitability(row) -> float:
    score = 0.0
    roe = row.get("roe") or 0
    pm = row.get("profit_margin") or 0
    em = row.get("_dupont_em") or 1

    if row.get("_is_leverage_roe"):
        adjusted_roe = roe / (max(em, 1) / settings.LEVERAGE_ROE_DIVISOR)
    else:
        adjusted_roe = roe

    if adjusted_roe >= 20:
        score += 7
    elif adjusted_roe >= 15:
        score += 6
    elif adjusted_roe >= 12:
        score += 5
    elif adjusted_roe >= 10:
        score += 4
    elif adjusted_roe >= 8:
        score += 2
    elif adjusted_roe > 0:
        score += 1

    if pm >= 30:
        score += 5
    elif pm >= 20:
        score += 4
    elif pm >= 15:
        score += 3
    elif pm >= 10:
        score += 2
    elif pm > 0:
        score += 1

    return score


# ── ⑤ 成长合理性 (0-10) ──────────────────────────────────────────────────────

def _f_growth_sanity(row) -> float:
    score = 5.0
    cagr5 = row.get("eps_cagr5")
    analyst = row.get("earnings_growth")
    pe = row.get("pe")
    eps = row.get("eps")

    if cagr5 is not None:
        if cagr5 > settings.CAGR5_MAX_THRESHOLD:
            if analyst is not None and analyst > 0:
                score -= 3
            elif analyst is not None and analyst < 0:
                score -= 5
            else:
                score -= 4
        elif cagr5 > 25:
            score -= 2
        elif cagr5 > 15:
            score -= 1
        elif cagr5 > 5:
            score += 1
        elif cagr5 > 0:
            pass
        elif cagr5 > -10:
            score -= 2
        else:
            score -= 4

    if eps and eps > 0 and analyst is not None:
        if analyst > 10:
            score += 2
        elif analyst > 5:
            score += 1
        elif analyst > 0:
            pass
        elif analyst > -10:
            score -= 1
        else:
            score -= 3

    if pe and pe > 0 and cagr5 and cagr5 > 0:
        peg = pe / cagr5
        if peg < 0.5:
            score += 2
        elif peg < 1.0:
            score += 1
        elif peg > 3:
            score -= 2

    rg = row.get("revenue_growth")
    if rg is not None:
        if rg > 10:
            score += 1
        elif rg < -10:
            score -= 2
        elif rg < 0:
            score -= 1

    return max(0, min(10, score))


# ── ⑥ 价格动量 (0-8) ────────────────────────────────────────────────────────

def _f_momentum(row) -> float:
    score = 4.0
    low_52w = row.get("low_52w")
    high_52w = row.get("high_52w")
    price = row.get("price")

    if low_52w and price and low_52w > 0:
        pct_above_low = (price / low_52w - 1) * 100
        if pct_above_low >= 50:
            score += 3
        elif pct_above_low >= 30:
            score += 2
        elif pct_above_low >= 15:
            score += 1
        elif pct_above_low < 5:
            score -= 3
        elif pct_above_low < 10:
            score -= 1

    if high_52w and price and high_52w > 0:
        pct_from_high = (high_52w - price) / high_52w * 100
        if pct_from_high > 50:
            score -= 2
        elif pct_from_high > 30:
            score -= 1
        elif pct_from_high < 15:
            score += 1

    return max(0, min(8, score))


# ── ⑦ 财务安全 (0-7) ─────────────────────────────────────────────────────────

def _f_safety(row) -> float:
    score = 4.0
    dte = row.get("debt_to_equity")
    cr = row.get("current_ratio")
    dy = row.get("div_yield") or 0

    if dte is not None:
        if dte < 50:
            score += 2
        elif dte < 100:
            score += 1
        elif dte > 300:
            score -= 2
        elif dte > 200:
            score -= 1

    if cr is not None:
        if cr >= 2.0:
            score += 1
        elif cr < 1.0:
            score -= 1

    if dy > 8:
        score -= 2
    elif dy > 5:
        score -= 1
    elif dy > 2:
        score += 1

    return max(0, min(7, score))


# ── ⑧ 资本配置 (0-3) ─────────────────────────────────────────────────────────

def _f_capital_allocation(row) -> float:
    score = 0.0

    shares_cur = row.get("shares_outstanding")
    shares_prev = row.get("shares_outstanding_prev")
    if shares_cur and shares_prev and shares_prev > 0:
        buyback_yield = (shares_prev - shares_cur) / shares_prev * 100
        if buyback_yield >= 5:
            score += 2.0
        elif buyback_yield >= 3:
            score += 1.5
        elif buyback_yield >= 1:
            score += 1.0
        elif buyback_yield >= 0:
            score += 0.5

    dy = row.get("div_yield") or 0
    if 1 < dy <= 6:
        score += 1.0
    elif dy > 0:
        score += 0.5

    return min(3, score)
