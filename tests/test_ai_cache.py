"""AI 缓存单元测试"""

import os

import pytest

from src.infrastructure.ai_cache import AiCache


@pytest.fixture
def cache(tmp_path):
    db = os.path.join(str(tmp_path), "ai_cache.db")
    c = AiCache(db)
    yield c
    c.close()


class TestAiCache:
    def test_miss_then_hit(self, cache):
        assert cache.get("us", "AAPL") is None
        cache.set("us", "AAPL", "护城河：品牌")
        assert cache.get("us", "AAPL") == "护城河：品牌"

    def test_market_isolated(self, cache):
        cache.set("us", "AAPL", "us-result")
        assert cache.get("cn", "AAPL") is None

    def test_ticker_isolated(self, cache):
        cache.set("us", "AAPL", "a")
        assert cache.get("us", "MSFT") is None

    def test_overwrite(self, cache):
        cache.set("us", "AAPL", "old")
        cache.set("us", "AAPL", "new")
        assert cache.get("us", "AAPL") == "new"

    def test_stats_and_clear(self, cache):
        cache.set("us", "AAPL", "a")
        cache.set("us", "MSFT", "b")
        assert cache.stats()["entries"] == 2
        cache.clear()
        assert cache.stats()["entries"] == 0
