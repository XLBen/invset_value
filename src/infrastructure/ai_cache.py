"""AI 分析结果持久化缓存 —— 避免每次运行重复调用付费 LLM

按 (market, ticker, 日期) 缓存护城河分析文本。同一交易日内命中直接返回，
跨日自动失效重算。

线程安全：所有写操作经同一连接串行化（moat 分析用线程池并发调用）。
"""

import os
import sqlite3
import threading
from datetime import datetime

from src.config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_cache (
    market      TEXT NOT NULL,
    ticker      TEXT NOT NULL,
    analysis    TEXT NOT NULL,
    created     TEXT NOT NULL,
    PRIMARY KEY (market, ticker)
)
"""


class AiCache:
    """sqlite 持久化缓存，线程安全。"""

    def __init__(self, db_path: str | None = None):
        if db_path is None:
            db_path = os.path.join(settings.CACHE_DIR, "ai_cache.db")
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._db_path = db_path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    @staticmethod
    def _today() -> str:
        return datetime.now().strftime("%Y-%m-%d")

    def get(self, market: str, ticker: str) -> str | None:
        """命中且为今日缓存则返回文本，否则 None"""
        with self._lock:
            row = self._conn.execute(
                "SELECT analysis, created FROM ai_cache WHERE market=? AND ticker=?",
                (market, ticker),
            ).fetchone()
        if row is None:
            return None
        analysis, created = row
        if created != self._today():
            return None
        return analysis

    def set(self, market: str, ticker: str, analysis: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO ai_cache (market, ticker, analysis, created) "
                "VALUES (?, ?, ?, ?)",
                (market, ticker, analysis, self._today()),
            )
            self._conn.commit()

    def clear(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM ai_cache")
            self._conn.commit()

    def stats(self) -> dict:
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM ai_cache").fetchone()[0]
        return {"entries": total, "db": self._db_path}

    def close(self) -> None:
        with self._lock:
            self._conn.close()
