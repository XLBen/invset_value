"""数据源 Provider 端口 —— 屏蔽各市场抓取差异

控制器只依赖 resolve_provider(market).fetch(...)，不再用 if/elif 按市场特判。
各 Provider 封装 v1 原有抓取逻辑（含回退），行为保持不变。
"""

import sys
from typing import Protocol

from src.infrastructure.akshare_client import fetch_all_stocks as akshare_cn_fetch
from src.infrastructure.akshare_client import fetch_all_stocks_hk as akshare_hk_fetch
from src.infrastructure.moex_client import fetch_all_stocks as moex_fetch
from src.infrastructure.yfinance_client import fetch_all_stocks as yahoo_fetch
from src.markets.ticker_lists import get_tickers


def _warn(text: str):
    print(f"      ⚠️  {text}")


def _fail(text: str):
    print(f"      ❌ {text}")


class MarketDataProvider(Protocol):
    """数据源端口：返回股票 dict 列表（未过滤基础面）。"""

    name: str

    def fetch(self, market, queue=None, connectivity_check=None) -> list: ...


class YahooProvider:
    """Yahoo Finance 通用（Wikipedia/指数成分 → Yahoo 两阶段抓取）"""

    name = "yahoo"

    def fetch(self, market, queue=None, connectivity_check=None) -> list:
        if connectivity_check is not None and not connectivity_check():
            print("  → Yahoo 被限流 | 网络不通")
            sys.exit(1)
        tickers = get_tickers(market)
        if len(tickers) < 20:
            _fail(f"股票列表仅 {len(tickers)} 只")
            sys.exit(1)

        return self._fetch_tickers(tickers, market, queue, connectivity_check, check_connectivity=False)

    @staticmethod
    def _fetch_tickers(
        tickers, market, queue, connectivity_check, check_connectivity: bool = True
    ) -> list:
        if check_connectivity and connectivity_check is not None and not connectivity_check():
            print("  → Yahoo 被限流 | 网络不通")
            sys.exit(1)
        todo = queue.get_todo(tickers)
        return yahoo_fetch(todo, queue=queue, market=market, enrich=False)


class AkshareCnProvider:
    """A 股：akshare（东财/腾讯）全量，失败回退 Yahoo"""

    name = "akshare_cn"

    def fetch(self, market, queue=None, connectivity_check=None) -> list:
        stocks = akshare_cn_fetch()
        if not stocks:
            _warn("akshare 失败，回退到 Yahoo Finance + Wikipedia 成分股")
            stocks = YahooProvider().fetch(market, queue, connectivity_check)
        return stocks


class AkshareHkProvider:
    """港股：akshare 拿全量 ticker（含小盘），再走 Yahoo 补基本面"""

    name = "akshare_hk"

    def fetch(self, market, queue=None, connectivity_check=None) -> list:
        hk_raw = akshare_hk_fetch()
        if hk_raw:
            hk_tickers = [s["ticker"] for s in hk_raw if s.get("ticker")]
            _warn(f"港股 akshare 获取 {len(hk_tickers)} 只 ticker，走 Yahoo 补基本面")
            return YahooProvider._fetch_tickers(hk_tickers, market, queue, connectivity_check)
        _warn("港股 akshare 失败，回退到 Yahoo Finance + Wikipedia 成分股")
        return YahooProvider().fetch(market, queue, connectivity_check)


class MoexProvider:
    """俄罗斯：MOEX ISS API"""

    name = "moex"

    def fetch(self, market, queue=None, connectivity_check=None) -> list:
        return moex_fetch()


def resolve_provider(market) -> MarketDataProvider:
    """按市场配置选择数据源适配器。"""
    if market.code == "hk":
        return AkshareHkProvider()
    if market.use_akshare:
        return AkshareCnProvider()
    if market.use_moex:
        return MoexProvider()
    return YahooProvider()
