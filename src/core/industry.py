"""行业分类与估值框架分配 — 2026修订：5个框架覆盖全市场不同类型的公司"""

FRAMEWORK_FINANCIAL = 0  # 银行/保险/券商
FRAMEWORK_CYCLICAL = 1   # 能源/材料/周期
FRAMEWORK_GROWTH = 2     # 科技/生物/高研发
FRAMEWORK_REIT = 3       # REIT/房地产信托
FRAMEWORK_GENERAL = 4    # 通用(消费品/工业/医疗/其他)
FRAMEWORK_SPECIAL = 5    # 特殊(控股/亏损转机)

FRAMEWORK_NAMES = {0: "金融", 1: "周期", 2: "科技成长", 3: "REIT", 4: "通用", 5: "特殊"}

FRAMEWORK_COEF = {
    0: 0.55, 1: 0.85, 2: 0.90, 3: 0.80, 4: 1.00, 5: 0.60,
}

_MAX_FINANCIAL_PCT = 0.20
_MAX_SINGLE_INDUSTRY_PCT = 0.30

# ── 关键词映射 ──────────────────────────────────────────────────────────────

_FINANCIAL = {
    "sector": ["financial services", "financial"],
    "industry": [
        "bank", "insurance", "capital markets", "financial data", "mortgage",
        "asset management", "diversified financial", "consumer finance",
        "credit services", "银行", "保险", "证券", "金融", "券商", "信托", "期货",
    ],
}

_CYCLICAL = {
    "sector": ["energy", "basic materials"],
    "industry": [
        "oil", "gas", "coal", "mining", "chemical", "steel", "aluminum",
        "copper", "paper", "lumber", "agricultural", "fertilizer", "exploration",
        "化工", "钢铁", "煤炭", "石油", "金属", "矿业", "农业", "纸业",
    ],
}

_GROWTH = {
    "sector": ["technology"],
    "industry": [
        "software", "semiconductor", "internet", "biotech", "information technology",
        "saas", "cloud", "ai", "cyber", "gaming", "digital", "e-commerce",
        "软件", "半导体", "互联网", "生物", "芯片", "人工智能", "游戏", "通信设备",
        "computer", "electronic", "solar", "renewable",
    ],
}

_REIT = {
    "industry": ["reit", "real estate", "房地产", "不动产", "地产", "property", "reits"],
}


def _match(keywords: dict, sector: str, industry: str) -> bool:
    for k in keywords.get("sector", []):
        if k in sector:
            return True
    for k in keywords.get("industry", []):
        if k in industry:
            return True
    return False


def classify(row) -> int:
    """根据 sector/industry 分配估值框架；PE为负或亏损 → 特殊框架5"""
    sector = str(row.get("sector", "") or "").lower()
    industry = str(row.get("industry", "") or "").lower()

    for kw, fw in [(_REIT, FRAMEWORK_REIT), (_FINANCIAL, FRAMEWORK_FINANCIAL),
                   (_CYCLICAL, FRAMEWORK_CYCLICAL), (_GROWTH, FRAMEWORK_GROWTH)]:
        if _match(kw, sector, industry):
            return _fallback_special(row, fw)

    return _fallback_special(row, FRAMEWORK_GENERAL)


def _fallback_special(row, preferred: int) -> int:
    pe = row.get("pe")
    eps = row.get("eps")
    if pe is None or (eps is not None and eps <= 0):
        return FRAMEWORK_SPECIAL
    return preferred


def is_financial(row) -> bool:
    return classify(row) == FRAMEWORK_FINANCIAL


def framework_cap_constraints(framework: int) -> tuple:
    """返回 (框架评分系数, 最终结果最大占比)。
    金融股框架系数×0.55（系统性压制），上限20%。特殊框架上限15%。"""
    return FRAMEWORK_COEF.get(framework, 1.0)


def max_financial_pct() -> float:
    return _MAX_FINANCIAL_PCT


def max_single_industry_pct() -> float:
    return _MAX_SINGLE_INDUSTRY_PCT
