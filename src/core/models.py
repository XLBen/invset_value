"""数据模型 —— Stock 的标准化字段定义"""

STOCK_FIELDS = [
    "ticker", "name", "sector", "industry",
    "price", "market_cap",
    "pe", "pb", "peg",
    "eps", "bvps", "roe",
    "div_yield", "revenue_growth", "earnings_growth",
    "debt_to_equity", "current_ratio", "profit_margin",
    "beta", "low_52w", "high_52w",
    "avg_eps", "eps_cagr5", "loss_years_5",
    "ncaav_ps", "refined_ncv_ps",
    "fv_pe", "fv_pb", "fv_peg", "fv_graham", "fv_epv",
    "score_pe", "score_pb", "score_peg", "score_graham", "score_epv",
    "qualified",
    "fair_price", "upside", "factor_score", "mispricing_score",
    "n_algos_pass", "factor_detail",
    "pe_val", "pb_val", "peg_val", "graham_val",
    "moat_analysis",
]

EXPORT_COL_MAP = {
    "ticker": "代码", "name": "名称", "sector": "板块", "industry": "行业",
    "price": "当前价格", "market_cap": "市值",
    "pe": "PE", "pb": "PB", "peg": "PEG", "roe": "ROE%",
    "eps": "EPS", "bvps": "BVPS", "div_yield": "股息率%",
    "avg_eps": "平均EPS", "eps_cagr5": "5年EPS增速%", "loss_years_5": "近5年亏损年数",
    "earnings_growth": "盈利增长%", "revenue_growth": "收入增长%",
    "debt_to_equity": "负债权益比", "current_ratio": "流动比率",
    "profit_margin": "净利率%", "beta": "Beta",
    "low_52w": "52周低", "high_52w": "52周高",
    "qualified": "入选算法", "n_algos_pass": "通过算法数",
    "factor_score": "因子评分", "mispricing_score": "综合评分(旧)",
    "fair_price": "合理价格", "upside": "上升空间%",
    "fv_pe": "PE法估值", "fv_pb": "PB法估值", "fv_peg": "PEG法估值",
    "fv_graham": "Graham法估值", "fv_epv": "EPV法估值",
    "score_pe": "PE评分", "score_pb": "PB评分", "score_peg": "PEG评分",
    "score_graham": "Graham评分", "score_epv": "EPV评分",
    "moat_analysis": "护城河分析(AI)",
}


def make_stock(ticker, name, price, market_cap, eps, market="us", **kwargs):
    """创建标准化的 Stock 字典"""
    s = {f: kwargs.get(f) for f in STOCK_FIELDS if f in kwargs}
    s.update({
        "ticker": ticker,
        "name": name,
        "price": round(price, 2) if price else None,
        "market_cap": market_cap,
        "eps": round(eps, 2) if eps else None,
        "market": market,
    })
    for k in ("pe", "pb", "peg", "bvps", "roe", "div_yield",
              "revenue_growth", "earnings_growth", "debt_to_equity",
              "current_ratio", "profit_margin", "beta", "low_52w", "high_52w"):
        v = kwargs.get(k)
        if v is not None and k != "roe":
            s[k] = round(v, 2) if isinstance(v, (int, float)) else v
        elif v is not None:
            s[k] = round(v, 2)
    return s
