"""指数退避 + 抖动 —— 纯函数，供抓取/重试层复用

抖动避免"打雷效应"（大批失败同时重试再次压垮服务）。
可注入 rng 以便确定性测试。
"""

import random
from typing import Any


def exponential_backoff(
    attempt: int,
    base: float = 30.0,
    cap: float = 600.0,
    jitter: float = 1.0,
    rng: Any = None,
) -> float:
    """第 attempt 次尝试（1 起）后的等待秒数。

    formula: base*2^(attempt-1)（封顶 cap） + [0, base*jitter) 均匀抖动。
    rng 默认使用 random 模块，可注入 random.Random(seed) 做确定性测试。
    """
    if rng is None:
        rng = random
    if attempt < 1:
        attempt = 1
    base = min(base * (2 ** (attempt - 1)), cap)
    return base + rng.uniform(0, base * jitter)
