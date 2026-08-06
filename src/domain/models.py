"""领域模型 —— 股票数据 schema（pydantic v2）

本模块是股票字段的**唯一来源**：
  - STOCK_FIELDS 由此派生（不再手写裸 list）
  - 内部/管道字段（下划线前缀）经 extra="allow" 透传，导出边界在
    data/adapter 层统一剥离（见 P2）

数据流仍为 dict（与 pandas/pipeline 兼容），本模型负责 schema 文档、
边界校验与类型化。抓取/筛选逻辑在 P2 接入后统一构造。
"""

from pydantic import BaseModel, ConfigDict


class Stock(BaseModel):
    """一只股票在选股管道中的完整记录（含估值/评分/护城河结果）。"""

    model_config = ConfigDict(
        extra="allow",        # 透传内部字段（_f_score 等）与未来新增字段
        allow_inf_nan=True,   # 财报数据常含 NaN，允许透传
        frozen=False,
    )

    # ── 基础标识 ──
    ticker: str
    name: str | None = None
    sector: str | None = None
    industry: str | None = None
    market: str | None = None

    # ── 行情 ──
    price: float | None = None
    market_cap: float | None = None
    beta: float | None = None
    low_52w: float | None = None
    high_52w: float | None = None

    # ── 基本面 ──
    pe: float | None = None
    pb: float | None = None
    peg: float | None = None
    eps: float | None = None
    bvps: float | None = None
    roe: float | None = None
    div_yield: float | None = None
    revenue_growth: float | None = None
    earnings_growth: float | None = None
    debt_to_equity: float | None = None
    current_ratio: float | None = None
    profit_margin: float | None = None

    # ── 历史盈利 ──
    avg_eps: float | None = None
    eps_cagr5: float | None = None
    loss_years_5: float | None = None

    # ── 资产估值 ──
    ncaav_ps: float | None = None
    refined_ncv_ps: float | None = None

    # ── 五算法估值结果 ──
    fv_pe: float | None = None
    fv_pb: float | None = None
    fv_peg: float | None = None
    fv_graham: float | None = None
    fv_epv: float | None = None
    score_pe: float | None = None
    score_pb: float | None = None
    score_peg: float | None = None
    score_graham: float | None = None
    score_epv: float | None = None
    pe_val: float | None = None
    pb_val: float | None = None
    peg_val: float | None = None
    graham_val: float | None = None

    # ── 筛选结果 ──
    qualified: str | None = None
    fair_price: float | None = None
    upside: float | None = None
    factor_score: float | None = None
    mispricing_score: float | None = None
    n_algos_pass: float | None = None
    factor_detail: dict | None = None

    # ── AI 分析 ──
    moat_analysis: str | None = None


def validate_record(record: dict) -> dict:
    """边界校验：记录必须符合 Stock schema（保留 extra 字段）。失败抛 ValidationError。"""
    return Stock.model_validate(record).model_dump()


STOCK_FIELDS = list(Stock.model_fields.keys())


# 导出列名映射（中文表头）。仅含真正要展示的字段。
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


def make_stock(ticker, name, price, market_cap, eps, market="us", **kwargs) -> dict:
    """创建标准化的 Stock 记录（dict，与 pandas/导出层兼容）。行为与 v1 完全一致。"""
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
