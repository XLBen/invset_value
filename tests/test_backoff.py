"""指数退避 + 抖动纯函数测试"""

import random

from src.infrastructure.backoff import exponential_backoff


class TestBackoff:
    def test_exponential_growth(self):
        rng = random.Random(0)
        b1 = exponential_backoff(1, base=30, cap=600, jitter=1.0, rng=rng)
        b2 = exponential_backoff(2, base=30, cap=600, jitter=1.0, rng=rng)
        b3 = exponential_backoff(3, base=30, cap=600, jitter=1.0, rng=rng)
        # base 30/60/120，抖动 ∈ [base, 2*base)
        assert 30 <= b1 < 60
        assert 60 <= b2 < 120
        assert 120 <= b3 < 240

    def test_capped(self):
        rng = random.Random(1)
        b10 = exponential_backoff(10, base=30, cap=600, jitter=1.0, rng=rng)
        # base 30*512=15360 → 封顶 600，抖动 ∈ [600,1200)
        assert 600 <= b10 < 1200

    def test_no_jitter_deterministic(self):
        assert exponential_backoff(1, base=30, cap=600, jitter=0.0, rng=random.Random(7)) == 30.0

    def test_matches_v1_formula(self):
        """与 v1 公式一致：min(base*2^(n-1), cap) + uniform(0, base*jitter)"""
        rng = random.Random(42)
        v = exponential_backoff(3, base=30, cap=600, jitter=1.0, rng=rng)
        # 若 jitter 无抖动，应为 120；这里应有 >120
        assert v >= 120.0
