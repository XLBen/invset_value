"""全球市场注册表 — 19 个市场"""

from src.markets._base import MarketConfig

# ── 单指数市场（Wikipedia 指数页） ────────────────────────────────────────

W = "https://en.wikipedia.org/wiki/"

markets: dict[str, MarketConfig] = {}

# 美股
markets["us"] = MarketConfig(
    code="us", name="美股",
    type="stocks", nasdaq_prefilter=True, use_github=True,
    probe="AAPL", pe_max=50, cap_min=5e9,
    wiki_pages=[
        ("S&P 500", W + "List_of_S%26P_500_companies"),
        ("S&P 400", W + "List_of_S%26P_400_companies"),
        ("S&P 600", W + "List_of_S%26P_600_companies"),
    ],
)

# A股
markets["cn"] = MarketConfig(
    code="cn", name="A股",
    type="stocks", use_akshare=True,
    probe="600519.SS", pe_max=30, cap_min=2e10,
    wiki_pages=[
        ("SSE 50", W + "SSE_50_Index"),
        ("CSI 300", W + "CSI_300_Index"),
        ("CSI 500", W + "CSI_500_Index"),
    ],
)

# 英股
markets["uk"] = MarketConfig(
    code="uk", name="英股", yf_suffix=".L",
    probe="HSBA.L", pe_max=30, cap_min=1e9,
    sources=[("FTSE 100", ".L"), ("FTSE 250", ".L"), ("FTSE 350", ".L")],
)

# 日股
markets["jp"] = MarketConfig(
    code="jp", name="日股", yf_suffix=".T",
    probe="7203.T", pe_max=25, cap_min=5e10,
    sources=[("Nikkei 225", ".T"), ("JPX-Nikkei 400", ".T")],
)

# 韩股
markets["kr"] = MarketConfig(
    code="kr", name="韩股", yf_suffix=".KS",
    probe="005930.KS", pe_max=20, cap_min=2e11,
    sources=[("KOSPI 200", ".KS"), ("KOSDAQ 150", ".KS")],
)

# 德股
markets["de"] = MarketConfig(
    code="de", name="德股", yf_suffix=".DE",
    probe="SAP.DE", pe_max=25, cap_min=1e9,
    sources=[("DAX", ".DE"), ("MDAX", ".DE"), ("SDAX", ".DE")],
)

# 法股
markets["fr"] = MarketConfig(
    code="fr", name="法股", yf_suffix=".PA",
    probe="MC.PA", pe_max=25, cap_min=1e9,
    sources=[("CAC 40", ".PA"), ("CAC Next 20", ".PA"), ("SBF 120", ".PA")],
)

# 西股
markets["es"] = MarketConfig(
    code="es", name="西股", yf_suffix=".MC",
    probe="SAN.MC", pe_max=25, cap_min=1e9,
    sources=[("IBEX 35", ".MC")],
)

# 意股
markets["it"] = MarketConfig(
    code="it", name="意股", yf_suffix=".MI",
    probe="UCG.MI", pe_max=25, cap_min=1e9,
    sources=[("FTSE MIB", ".MI"), ("FTSE Italia Mid Cap", ".MI")],
)

# 港股
markets["hk"] = MarketConfig(
    code="hk", name="港股", yf_suffix=".HK",
    use_akshare=True, probe="0700.HK", pe_max=30, cap_min=2e10,
    sources=[("Hang Seng", ".HK"), ("HSCEI", ".HK"), ("HSCCI", ".HK")],
)

# 印度
markets["in"] = MarketConfig(
    code="in", name="印度", yf_suffix=".NS",
    probe="RELIANCE.NS", pe_max=35, cap_min=2e10,
    sources=[("NIFTY 50", ".NS"), ("NIFTY Next 50", ".NS"), ("NIFTY Midcap 150", ".NS")],
)

# 澳洲
markets["au"] = MarketConfig(
    code="au", name="澳洲", yf_suffix=".AX",
    probe="CBA.AX", pe_max=30, cap_min=1e9,
    sources=[("ASX 200", ".AX"), ("ASX 300", ".AX")],
)

# 俄罗斯
markets["ru"] = MarketConfig(
    code="ru", name="俄罗斯",
    type="stocks", use_moex=True,
    probe="SBER", pe_max=15, cap_min=5e10,
)

# ── 区域合并市场（多指数） ─────────────────────────────────────────────────

# 南美 (6 国)
markets["sa"] = MarketConfig(
    code="sa", name="南美", type="multi",
    yf_suffix=".SA", probe="PETR4.SA", pe_max=20, cap_min=5e8,
    sources=[
        ("BOVESPA", ".SA"), ("IPC", ".MX"), ("IPSA", ".SN"),
        ("S&P Lima", ".LM"), ("COLCAP", ".CO"), ("MERVAL", ".BA"),
    ],
)

# 中东 (5 国)
markets["me"] = MarketConfig(
    code="me", name="中东", type="multi",
    yf_suffix=".SR", probe="2222.SR", pe_max=25, cap_min=1e9,
    sources=[
        ("Tadawul", ".SR"), ("TA-125", ".TA"),
        ("DFM", ".DU"), ("QE Index", ".QA"),
    ],
)

# 北欧 (4 国)
markets["no"] = MarketConfig(
    code="no", name="北欧", type="multi",
    yf_suffix=".ST", probe="ERIC-B.ST", pe_max=25, cap_min=1e9,
    sources=[
        ("OMXS30", ".ST"), ("OBX", ".OL"),
        ("OMXC25", ".CO"), ("OMXH25", ".HE"),
    ],
)

# 东南亚 (5 国)
markets["se"] = MarketConfig(
    code="se", name="东南亚", type="multi",
    yf_suffix=".SI", probe="D05.SI", pe_max=25, cap_min=5e8,
    sources=[
        ("STI", ".SI"), ("SET50", ".BK"),
        ("LQ45", ".JK"), ("KLCI", ".KL"), ("PSEi", ".PS"),
    ],
)

# 东欧 (4 国)
markets["ee"] = MarketConfig(
    code="ee", name="东欧", type="multi",
    yf_suffix=".WA", probe="PKO.WA", pe_max=20, cap_min=5e8,
    sources=[
        ("WIG20", ".WA"), ("PX", ".PR"),
        ("BUX", ".BU"), ("BIST100", ".IS"),
    ],
)

# 非洲 (4 国)
markets["af"] = MarketConfig(
    code="af", name="非洲", type="multi",
    yf_suffix=".JO", probe="AGL.JO", pe_max=25, cap_min=5e8,
    sources=[
        ("Top 40", ".JO"), ("EGX30", ".CA"),
        ("NGX30", ".LG"), ("MASI", ".CS"),
    ],
)

# 巴尔干 (3 国)
markets["ba"] = MarketConfig(
    code="ba", name="巴尔干", type="multi",
    yf_suffix=".AT", probe="ETE.AT", pe_max=20, cap_min=2e8,
    sources=[
        ("ATHEX 20", ".AT"), ("CROBEX", ".ZAG"), ("BELEX15", ".BGD"),
    ],
)

# 中亚 (1 国)
markets["ca"] = MarketConfig(
    code="ca", name="中亚", type="multi",
    yf_suffix=".KZ", probe="HSBK.KZ", pe_max=20, cap_min=2e8,
    sources=[
        ("KASE", ".KZ"),
    ],
)
