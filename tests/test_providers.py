"""数据源 Provider 测试：路由选择 + 网络不通时硬失败（不触网）"""

import pytest

from src.data.providers import (
    AkshareCnProvider,
    AkshareHkProvider,
    MoexProvider,
    YahooProvider,
    resolve_provider,
)
from src.markets.registry import markets


class TestResolveProvider:
    def test_us_yahoo(self):
        assert isinstance(resolve_provider(markets["us"]), YahooProvider)

    def test_cn_akshare(self):
        assert isinstance(resolve_provider(markets["cn"]), AkshareCnProvider)

    def test_hk_akshare(self):
        assert isinstance(resolve_provider(markets["hk"]), AkshareHkProvider)

    def test_ru_moex(self):
        assert isinstance(resolve_provider(markets["ru"]), MoexProvider)

    def test_uk_yahoo(self):
        assert isinstance(resolve_provider(markets["uk"]), YahooProvider)


class TestYahooProvider:
    def test_fetch_exits_when_unreachable(self):
        """Yahoo 不通时硬失败（SystemExit），不触网"""
        with pytest.raises(SystemExit):
            YahooProvider().fetch(None, None, connectivity_check=lambda: False)

    def test_fetch_tickers_exits_when_unreachable(self):
        with pytest.raises(SystemExit):
            YahooProvider._fetch_tickers([], None, None, lambda: False)


class TestFallbackPaths:
    def test_akshare_cn_fallback_uses_yahoo(self, monkeypatch):
        """akshare 返回空 → 回退 Yahoo；用连通性为 False 证明走了回退（应 SystemExit）"""
        monkeypatch.setattr("src.data.providers.akshare_cn_fetch", lambda: [])
        with pytest.raises(SystemExit):
            AkshareCnProvider().fetch(None, queue=None, connectivity_check=lambda: False)

    def test_akshare_hk_fallback_uses_yahoo(self, monkeypatch):
        monkeypatch.setattr("src.data.providers.akshare_hk_fetch", lambda: [])
        with pytest.raises(SystemExit):
            AkshareHkProvider().fetch(None, queue=None, connectivity_check=lambda: False)
