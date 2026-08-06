"""轻量进程内 IP 限流（令牌桶）—— 保护 /api/analyze 不被刷爆 DeepSeek 额度"""

import threading
import time


class IPRateLimiter:
    """按 IP 限速。每 IP 独立桶，超限返回剩余等待秒数（0 表示放行）。"""

    def __init__(self, capacity: float = 10.0, refill_per_sec: float = 0.2):
        # 默认容量 10 次，每秒补充 0.2（≈ 每 5 秒 1 次），本地工具够用
        self._capacity = capacity
        self._refill = refill_per_sec
        self._buckets: dict[str, tuple[float, float]] = {}  # ip -> (tokens, last_ts)
        self._lock = threading.Lock()

    def allow(self, ip: str) -> float:
        """返回 0 表示放行；>0 表示需等待的秒数。"""
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get(ip, (self._capacity, now))
            tokens = min(self._capacity, tokens + (now - last) * self._refill)
            if tokens >= 1.0:
                self._buckets[ip] = (tokens - 1.0, now)
                return 0.0
            wait = (1.0 - tokens) / self._refill
            self._buckets[ip] = (tokens, now)
            return round(wait, 1)
