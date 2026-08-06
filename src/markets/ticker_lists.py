"""股票列表获取 —— 按市场配置取 ticker 列表"""

import sys
import time

from src.config import settings
from src.infrastructure.helpers import fetch_html_tables, fetch_json, is_valid_ticker


def get_tickers(market) -> list:
    """根据 MarketConfig 获取该市场的全量股票代码列表"""
    print(f"\n🔍 获取 {market.name} 股票列表...")

    tickers = []

    # NASDAQ API 全量预筛（仅美股，覆盖含小盘的全市场；优先于指数成分）
    if market.nasdaq_prefilter:
        tickers = _from_nasdaq(market.code)
        if tickers:
            return tickers

    # Wikipedia 指数（单国 & 多国）
    if market.sources:
        tickers = _from_wikipedia_indices(market.sources)
        if tickers:
            if market.code == "hk":
                tickers = _hk_suffix(tickers)
            return tickers

    # 单指数市场 (Wikipedia)
    if market.wiki_pages:
        tickers = _from_wikipedia_pages(market.wiki_pages)
        if tickers:
            if market.code == "cn":
                tickers = _cn_suffix(tickers)
            return tickers
        # wiki_pages 配置了但全失败 → 不降级到美股，直接报错
        print(f"❌ {market.name} Wikipedia 指数页全部获取失败")
        sys.exit(1)

    # GitHub 兜底
    if market.use_github:
        tickers = _from_github()
        if tickers:
            return tickers

    # Wikipedia S&P 降级 — 仅对无明确数据源的市场兜底（如 us 的 use_github 也失败时）
    if market.sources or market.wiki_pages:
        print(f"❌ {market.name} 所有 Wikipedia 数据源均失败，无法获取股票列表")
        sys.exit(1)

    tickers = _from_wikipedia_sp()
    if tickers:
        print(f"   ⚠️  降级到 Wikipedia S&P 1500: {len(tickers)} 只")
        return tickers

    print(f"❌ {market.name} 所有数据源均失败")
    sys.exit(1)


def _from_nasdaq(market_code: str = "us") -> list:
    """NASDAQ API: 市值预筛（阈值按市场配置 TICKER_CAP_MIN）"""
    try:
        url = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&download=true"
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": "https://www.nasdaq.com/market-activity/stocks/screener",
            "Origin": "https://www.nasdaq.com",
        }
        data = fetch_json(url, headers=headers, timeout=20)
        rows = data.get("data", {}).get("rows", [])
        tickers, caps = [], []
        for r in rows:
            sym = r.get("symbol", "").strip()
            if is_valid_ticker(sym):
                tickers.append(sym)
                try:
                    cap_str = r.get("marketCap", "0").replace(",", "")
                    cap = float(cap_str) if cap_str and cap_str != "0" else None
                except (ValueError, TypeError):
                    cap = None
                caps.append(cap)
        cap_min = settings.TICKER_CAP_MIN.get(market_code, settings.TICKER_CAP_MIN["default"])
        pre = [t for t, c in zip(tickers, caps) if c is None or c >= cap_min]
        drop = len(tickers) - len(pre)
        print(f"   ✅ NASDAQ API: {len(tickers)} 只, 市值<{cap_min/1e8:.0f}亿排除 {drop} 只, 保留 {len(pre)} 只")
        return pre
    except Exception as e:
        print(f"   ⚠️  NASDAQ API 失败: {e}")
        return []


def _from_github() -> list:
    """GitHub 静态列表"""
    import requests
    url = "https://raw.githubusercontent.com/rreichel3/US-Stock-Symbols/main/all/all_tickers.txt"
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        r.raise_for_status()
        tickers = [line.strip() for line in r.text.split("\n") if is_valid_ticker(line.strip())]
        print(f"   ✅ GitHub 静态列表: {len(tickers)} 只")
        return tickers
    except Exception as e:
        print(f"   ⚠️  GitHub: {e}")
        return []


def _from_wikipedia_pages(pages: list) -> list:
    """从 Wikipedia 指数页获取成分股列表 (带后缀)"""
    all_tickers = []
    for name, url in pages:
        try:
            tables = fetch_html_tables(url)
            col, raw = None, []
            for t in tables:
                for c in t.columns:
                    cl = str(c).lower()
                    if any(k in cl for k in ("ymbol", "icker", "code")):
                        col = c
                        break
                if col is not None:
                    raw = t[col].astype(str).tolist()
                    break
            if col is None:
                print(f"   ⚠️  {name}: 未找到代码列")
                continue
            tickers = _extract_tickers(raw)
            # For cn market, also try extracting SSE:XXXX format
            if not tickers:
                tickers = [_extract_code(s) for s in raw if is_valid_ticker(_extract_code(s))]
            all_tickers.extend(tickers)
            print(f"   ✓ {name}: {len(tickers)} 只")
        except Exception as e:
            print(f"   ⚠️  {name}: {e}")
        time.sleep(2)
    # 去重
    seen = set()
    unique = []
    for t in all_tickers:
        if is_valid_ticker(t) and t not in seen:
            unique.append(t)
            seen.add(t)
    return unique


def _from_wikipedia_indices(sources: list) -> list:
    """多指数合并: sources = [("指数名", "后缀"), ...]"""
    all_tickers: list[tuple] = []  # (ticker, suffix)
    wiki_base = "https://en.wikipedia.org/wiki/"

    index_to_wiki = {
        "BOVESPA": wiki_base + "Ibovespa",
        "IPC": wiki_base + "Índice_de_Precios_y_Cotizaciones",
        "IPSA": wiki_base + "IPSA_(index)",
        "S&P Lima": wiki_base + "S%26P/BVL_Peru_General_Index",
        "COLCAP": wiki_base + "COLCAP",
        "MERVAL": wiki_base + "MERVAL",
        "Tadawul": wiki_base + "Tadawul",
        "FTSE 100": wiki_base + "FTSE_100_Index",
        "FTSE 250": wiki_base + "FTSE_250_Index",
        "FTSE 350": wiki_base + "FTSE_350_Index",
        "DAX": wiki_base + "DAX",
        "MDAX": wiki_base + "MDAX",
        "SDAX": wiki_base + "SDAX",
        "CAC 40": wiki_base + "CAC_40",
        "CAC Next 20": wiki_base + "CAC_Next_20",
        "SBF 120": wiki_base + "SBF_120",
        "IBEX 35": wiki_base + "IBEX_35",
        "FTSE MIB": wiki_base + "FTSE_MIB",
        "FTSE Italia Mid Cap": wiki_base + "FTSE_Italia_Mid_Cap",
        "Nikkei 225": wiki_base + "Nikkei_225",
        "JPX-Nikkei 400": wiki_base + "JPX-Nikkei_Index_400",
        "KOSPI 200": wiki_base + "KOSPI_200",
        "KOSDAQ 150": wiki_base + "KOSDAQ_150",
        "Hang Seng": wiki_base + "Hang_Seng_Index",
        "HSCEI": wiki_base + "Hang_Seng_China_Enterprises_Index",
        "HSCCI": wiki_base + "Hang_Seng_China-Affiliated_Corporations_Index",
        "NIFTY 50": wiki_base + "NIFTY_50",
        "NIFTY Next 50": wiki_base + "NIFTY_Next_50",
        "NIFTY Midcap 150": wiki_base + "NIFTY_Midcap_150",
        "ASX 200": wiki_base + "S%26P/ASX_200",
        "ASX 300": wiki_base + "S%26P/ASX_300",
        "MOEX": wiki_base + "MOEX_Russia_Index",
        "OMXS30": wiki_base + "OMX_Stockholm_30",
        "OBX": wiki_base + "OBX_Index",
        "OMXC25": wiki_base + "OMX_Copenhagen_25",
        "OMXH25": wiki_base + "OMX_Helsinki_25",
        "STI": wiki_base + "Straits_Times_Index",
        "SET50": wiki_base + "SET50_Index",
        "LQ45": wiki_base + "LQ45",
        "KLCI": wiki_base + "FTSE_Bursa_Malaysia_KLCI",
        "PSEi": wiki_base + "PSE_Composite_Index",
        "Top 40": wiki_base + "FTSE/JSE_All-Share_Index",
        "EGX30": wiki_base + "EGX_30",
        "NGX30": wiki_base + "Nigerian_Exchange",
        "MASI": wiki_base + "Moroccan_All_Shares_Index",
        "WIG20": wiki_base + "WIG_20",
        "PX": wiki_base + "PX_Index",
        "BUX": wiki_base + "Budapest_Stock_Exchange",
        "BIST100": wiki_base + "BIST_100",
        "ATHEX 20": wiki_base + "Athex_20",
        "CROBEX": wiki_base + "CROBEX",
        "BELEX15": wiki_base + "BELEX15",
        "TA-125": wiki_base + "TA-125_Index",
        "DFM": wiki_base + "Dubai_Financial_Market",
        "QE Index": wiki_base + "Qatar_Exchange",
        "KASE": wiki_base + "Kazakhstan_Stock_Exchange",
    }

    for idx_name, suffix in sources:
        url = index_to_wiki.get(idx_name)
        if not url:
            print(f"   ⚠️  {idx_name}: 无 Wikipedia 映射")
            continue
        try:
            tables = fetch_html_tables(url)
            col, raw = None, []
            for t in tables:
                for c in t.columns:
                    cl = str(c).lower()
                    if any(k in cl for k in ("ymbol", "icker", "code")):
                        col, raw = c, t[c].astype(str).tolist()
                        break
                if col is not None:
                    break
            if col is None:
                print(f"   ⚠️  {idx_name}: 未找到代码列")
                continue
            tickers = _extract_tickers(raw)
            if not tickers:
                tickers = [_extract_code(s) for s in raw if is_valid_ticker(_extract_code(s))]
            for t in tickers:
                all_tickers.append((t, suffix))
            print(f"   ✓ {idx_name}: {len(tickers)} 只")
        except Exception as e:
            print(f"   ⚠️  {idx_name}: {e}")
        time.sleep(2)

    # 去重 + 合法校验 + 补后缀
    seen = set()
    unique = []
    for t, sfx in all_tickers:
        if not is_valid_ticker(t):
            continue
        if "." not in t and sfx and not t.endswith(sfx):
            t = t + sfx
        if t not in seen:
            unique.append(t)
            seen.add(t)
    return unique


def _from_wikipedia_sp() -> list:
    """S&P 500 + 400 + 600 兜底"""
    urls = {
        "S&P 500": "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
        "S&P 400": "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies",
        "S&P 600": "https://en.wikipedia.org/wiki/List_of_S%26P_600_companies",
    }
    all_tickers = []
    for name, url in urls.items():
        try:
            tables = fetch_html_tables(url)
            tickers = tables[0]["Symbol"].tolist()
            all_tickers.extend(tickers)
            print(f"   ✓ {name}: {len(tickers)} 只")
        except Exception as e:
            print(f"   ⚠️  {name}: {e}")
    return list(dict.fromkeys(all_tickers))


def _extract_tickers(raw: list) -> list:
    """从原始列表提取有效 ticker"""
    result = []
    for v in raw:
        s = str(v).strip()
        if not s or s.lower() in ("nan", "none", "—", "-", ""):
            continue
        if is_valid_ticker(s):
            result.append(s)
    return result


def _extract_code(val: str) -> str:
    """从 'SSE: 600028' 中提取纯代码 '600028'"""
    if ":" in val:
        val = val.split(":")[-1]
    return val.strip()


def _cn_suffix(tickers: list) -> list:
    """A 股代码补后缀：6xxx→.SS（沪市），0xxx/3xxx→.SZ（深市）"""
    result = []
    for t in tickers:
        t = str(t).strip()
        if not is_valid_ticker(t):
            continue
        if t.endswith(".SS") or t.endswith(".SZ"):
            result.append(t)
        elif t[0] == "6":
            result.append(t + ".SS")
        elif t[0] in ("0", "3"):
            result.append(t + ".SZ")
        else:
            result.append(t + ".SS")
    print(f"   🏷️  沪市/深市后缀: {len(result)} 只")
    return result


def _hk_suffix(tickers: list) -> list:
    """港股代码补零到 4 位 + .HK 后缀"""
    result = []
    for t in tickers:
        t = str(t).strip()
        if not is_valid_ticker(t):
            continue
        if t.endswith(".HK"):
            code = t[:-3]
        else:
            code = t
        padded = code.zfill(4)
        result.append(padded + ".HK")
    print(f"   🏷️  港股补零+后缀: {len(result)} 只")
    return result
