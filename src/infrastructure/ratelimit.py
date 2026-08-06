"""令牌桶限速器（支持间隔抖动，拟人化行为）"""

import time
import random


class RateLimiter:
    def __init__(self, rate: float, jitter: float = 0.0):
        self.rate = rate
        self.tokens = rate
        self.last = time.monotonic()
        self.jitter = jitter

    def acquire(self):
        now = time.monotonic()
        self.tokens = min(self.rate, self.tokens + (now - self.last) * self.rate)
        self.last = now
        if self.tokens < 1:
            delay = (1 - self.tokens) / self.rate
            if self.jitter > 0:
                delay *= 1 - self.jitter + random.random() * self.jitter * 2
            time.sleep(delay)
            self.tokens = 0
        else:
            self.tokens -= 1
