"""数据缓存 —— 交易日检测 + parquet 读写"""

import os
import pandas as pd
import pytz
from datetime import datetime, timedelta
from src.config import settings


_nyse_cal = None


def _get_nyse_calendar():
    """懒加载 NYSE 交易日历（避免启动时 import 大库）"""
    global _nyse_cal
    if _nyse_cal is None:
        import pandas_market_calendars as mcal
        _nyse_cal = mcal.get_calendar("NYSE")
    return _nyse_cal


def detect_cache_date() -> str:
    """
    智能检测当前应使用的交易日期（YYYY-MM-DD）。
    
    规则：
       1. 取纽约当前时刻
       2. 查 NYSE 交易日历，确认今天是否交易日
       3. 是非交易日 → 返回上一个交易日
       4. 是交易日 + 在市场时间(9:30-16:00 ET) → 返回今天
       5. 是交易日 + 盘前(9:30前)      → 返回上一个交易日
       6. 是交易日 + 盘后(16:00后)    → 返回今天
    """
    nyse = _get_nyse_calendar()
    eastern = pytz.timezone("US/Eastern")
    now_et = datetime.now(eastern)
    today = now_et.date()

    # 查近期 10 个日历日的交易时间表
    start = today - timedelta(days=10)
    end = today + timedelta(days=2)
    try:
        schedule = nyse.schedule(start_date=start, end_date=end)
    except Exception:
        # 降级：直接假设今天是交易日
        return today.strftime("%Y-%m-%d")

    # 所有 ≤ 今天的交易日
    valid = schedule[schedule.index.date <= today]
    if len(valid) == 0:
        return today.strftime("%Y-%m-%d")

    last_trading = valid.index[-1]
    last_trading_date = last_trading.date()

    # 今天不是交易日 → 返回上个交易日
    if last_trading_date != today:
        return last_trading_date.strftime("%Y-%m-%d")

    # 今天是交易日，判断是否在交易时段内
    row = valid.loc[last_trading]
    market_open = row["market_open"].to_pydatetime()
    market_close = row["market_close"].to_pydatetime()

    if market_open <= now_et < market_close:
        # 市场中 → 用今天数据
        return today.strftime("%Y-%m-%d")
    elif now_et < market_open:
        # 盘前 → 用上个交易日数据
        prev = valid.index[:-1]  # 去掉今天的
        if len(prev) == 0:
            return today.strftime("%Y-%m-%d")
        return prev[-1].date().strftime("%Y-%m-%d")
    else:
        # 盘后 (≥16:00) → 用今天数据
        return today.strftime("%Y-%m-%d")


def cache_path(cache_date: str, market: str = "") -> str:
    """返回缓存文件路径: output/cache/2026-08-03/us/stocks.parquet"""
    d = os.path.join(settings.CACHE_DIR, cache_date, market) if market else os.path.join(settings.CACHE_DIR, cache_date)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "stocks.parquet")


def load_cached(cache_date: str, market: str = "") -> pd.DataFrame | None:
    """从 parquet 加载已缓存的股票数据，不存在返回 None"""
    fp = cache_path(cache_date, market)
    if os.path.exists(fp):
        df = pd.read_parquet(fp)
        if not df.empty:
            return df
    return None


def save_cache(df: pd.DataFrame, cache_date: str, market: str = ""):
    """将原始抓取数据存入 parquet"""
    fp = cache_path(cache_date, market)
    df.to_parquet(fp, index=False)
    print(f"\n💾 数据已缓存: {fp}")
