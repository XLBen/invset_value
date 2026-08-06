"""A股数据仓库 — 多数据源回退 (东财 → 腾讯)；基础面由 baostock 单遍补（见 financials.py）"""

import logging
import warnings

import pandas as pd

from src.config import settings
from src.core.models import make_stock

warnings.filterwarnings("ignore")
logging.getLogger("akshare").setLevel(logging.CRITICAL)

FULL_FETCH_BATCH = 300


def fetch_all_stocks(tickers: list | None = None) -> list:
    """从东财/腾讯回退抓取 A 股全量数据"""
    print("\n🚀 使用 akshare 获取 A股数据...")

    # ── ① 东方财富（最快最全：价/PE/PB/市值） ──
    try:
        import akshare as ak
        df = ak.stock_zh_a_spot_em()
        if df is not None and len(df) > 0:
            print(f"   ✅ 东方财富返回 {len(df)} 只 A股")
            return _parse_eastmoney(df)
    except Exception as e:
        print(f"   ⚠️  东方财富被屏蔽: {e}")

    # ── ② 腾讯（价/PE/市值，无 PB → 用 baostock 补） ──
    print("   ↩️  回退到腾讯源...")
    try:
        import akshare as ak
        df = ak.stock_zh_a_spot_tx()
        if df is not None and len(df) > 0:
            print(f"   ✅ 腾讯返回 {len(df)} 只 A股")
            return _parse_tencent(df)
    except Exception as e:
        print(f"   ❌ 腾讯也失败: {e}")

    return []


def _parse_eastmoney(df: pd.DataFrame) -> list:
    """解析东方财富实时行情"""
    stocks = []
    for _, row in df.iterrows():
        try:
            code = str(row.get("代码", "")).strip()
            name = str(row.get("名称", "")).strip()
            price = float(row.get("最新价", 0) or 0)
            pe = float(row.get("市盈率-动态", 0) or 0)
            pb = float(row.get("市净率", 0) or 0)
            market_cap = float(row.get("总市值", 0) or 0)

            if price <= 0 or market_cap < settings.MIN_MARKET_CAP * 0.5:
                continue
            if pe <= 0 or pe > settings.MAX_PE:
                pe = 0

            stocks.append(make_stock(
                ticker=code, name=name, price=price,
                market_cap=market_cap if market_cap > 0 else None,
                eps=(price / pe) if pe > 0 else 0.01,
                sector="A股",
                industry=row.get("行业", "Other") or "Other",
                pe=round(pe, 2) if pe > 0 else None,
                pb=round(pb, 2) if pb > 0 else None,
                bvps=(price / pb) if pb > 0 else None,
                roe=None,
                peg=None,
                market="cn",
            ))
        except Exception:
            continue

        if len(stocks) % 500 == 0:
            print(f"   已处理: {len(stocks)} 只")

    print(f"   ✅ A股解析完成: {len(stocks)} 只")
    return stocks


def fetch_all_stocks_hk(tickers: list | None = None) -> list:
    """港股全量抓取：东财 stock_hk_spot_em → 新浪 stock_hk_spot 双源回退"""
    print("\n🚀 使用 akshare 获取港股数据...")

    # ── ① 东方财富（全量含权证/GEM） ──
    try:
        import akshare as ak
        df = ak.stock_hk_spot_em()
        if df is not None and len(df) > 0:
            print(f"   ✅ 东财港股返回 {len(df)} 只")
            return _parse_hk_em(df)
    except Exception as e:
        print(f"   ⚠️  东财港股被屏蔽: {e}")

    # ── ② 新浪（正股，已验证可用） ──
    print("   ↩️  回退到新浪港股源...")
    try:
        import akshare as ak
        df = ak.stock_hk_spot()
        if df is not None and len(df) > 0:
            print(f"   ✅ 新浪港股返回 {len(df)} 只")
            return _parse_hk_sina(df)
    except Exception as e:
        print(f"   ❌ 新浪港股也失败: {e}")

    return []


def _parse_hk_em(df: pd.DataFrame) -> list:
    """解析东财港股实时行情"""
    stocks = []
    for _, row in df.iterrows():
        try:
            code = str(row.get("代码", "")).strip()
            name = str(row.get("名称", "")).strip()
            price = float(row.get("最新价", 0) or 0)
            pe = float(row.get("市盈率", 0) or 0)
            pb = float(row.get("市净率", 0) or 0)
            market_cap = float(row.get("总市值", 0) or 0)

            if price <= 0 or market_cap < settings.MIN_MARKET_CAP * 0.1:
                continue
            if pe <= 0 or pe > settings.MAX_PE:
                pe = 0

            stocks.append(make_stock(
                ticker=_hk_code(code),
                name=name or code, price=price,
                market_cap=market_cap if market_cap > 0 else None,
                eps=(price / pe) if pe > 0 else 0.01,
                sector="港股",
                industry=row.get("行业", "Other") or "Other",
                pe=round(pe, 2) if pe > 0 else None,
                pb=round(pb, 2) if pb > 0 else None,
                bvps=(price / pb) if pb > 0 else None,
                roe=None, peg=None,
                market="hk",
            ))
        except Exception:
            continue
    print(f"   ✅ 港股东财解析完成: {len(stocks)} 只")
    return stocks


def _parse_hk_sina(df: pd.DataFrame) -> list:
    """解析新浪港股实时行情：代码补零到4位+.HK，仅正股（交易类型=100 或非权证）"""
    stocks = []
    skipped = 0
    for _, row in df.iterrows():
        try:
            code = str(row.get("代码", "")).strip()
            name = str(row.get("中文名称", "")).strip()
            price = float(row.get("最新价", 0) or 0)
            trade_type = str(row.get("交易类型", ""))
            # 过滤权证/牛熊证（交易类型非空数字）
            if trade_type and trade_type.isdigit() and int(trade_type) != 100:
                skipped += 1
                continue

            if price <= 0:
                continue

            stocks.append(make_stock(
                ticker=_hk_code(code),
                name=name or code, price=price,
                market_cap=None,  # 新浪源无市值，由 yfinance 补
                eps=0.01,
                sector="港股",
                industry="Other",
                pe=None, pb=None, bvps=None, roe=None, peg=None,
                market="hk",
            ))
        except Exception:
            continue
    print(f"   ✅ 港股新浪解析完成: {len(stocks)} 只（排除非正股 {skipped}）")
    return stocks


def _hk_code(code6: str) -> str:
    """港股代码 → 4位补零 + .HK 后缀（如 '1' → '0001.HK'，'00001' → '0001.HK'）"""
    digits = "".join(ch for ch in str(code6) if ch.isdigit())
    if len(digits) > 4:
        digits = digits[-4:]
    return digits.zfill(4) + ".HK"


def _parse_tencent(df: pd.DataFrame) -> list:
    """解析腾讯实时行情：剥前缀、亿元→元、由 PE 推 EPS。基础面由 baostock 单遍补。"""
    stocks = []
    for _, row in df.iterrows():
        try:
            raw = str(row.get("code", "")).strip()
            name = str(row.get("name", "")).strip()
            code = raw[2:] if len(raw) > 2 and raw[:2].isalpha() else raw
            price = float(row.get("zxj", 0) or 0)
            pe = float(row.get("pe_ttm", 0) or 0)
            market_cap = float(row.get("zsz", 0) or 0) * 1e8  # 亿元 → 元

            if price <= 0 or market_cap < settings.MIN_MARKET_CAP * 0.5:
                continue
            if pe <= 0 or pe > settings.MAX_PE:
                pe = 0

            stocks.append(make_stock(
                ticker=code, name=name, price=price,
                market_cap=market_cap if market_cap > 0 else None,
                eps=(price / pe) if pe > 0 else 0.01,
                sector="A股",
                industry=row.get("stock_type", "Other") or "Other",
                pe=round(pe, 2) if pe > 0 else None,
                pb=None,
                bvps=None,
                roe=None,
                peg=None,
                market="cn",
            ))
        except Exception:
            continue

        if len(stocks) % 500 == 0:
            print(f"   已处理: {len(stocks)} 只")

    print(f"   ✅ 腾讯解析完成: {len(stocks)} 只")
    return stocks
