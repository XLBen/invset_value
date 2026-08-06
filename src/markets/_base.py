"""市场配置基类"""

from dataclasses import dataclass, field


@dataclass
class MarketConfig:
    code: str           # "us" "cn" "uk" ...
    name: str           # "美股" "A股" ...
    type: str = "stocks"  # "stocks" | "multi" (多指数合并)
    # — 数据源 —
    yf_suffix: str = ""        # yfinance 后缀, 如 ".L" ".T" ".SA"
    probe: str = "AAPL"        # 探活用 ticker
    # — 筛选阈值 —
    pe_max: float = 50
    cap_min: float = 5e9
    roe_min: float = 0.10
    # — ticker 来源 —
    sources: list = field(default_factory=list)  # [("指数名", "后缀"), ...]
    nasdaq_prefilter: bool = False  # NASDAQ API 预筛（仅 us）
    use_akshare: bool = False       # A股用 akshare
    use_moex: bool = False          # 俄股用 MOEX
    use_github: bool = False        # Wikipedia无数据时用 GitHub
    wiki_pages: list = field(default_factory=list)  # Wikipedia 指数页 URL
