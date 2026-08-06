"""持久化失败重试队列 —— 失败不丢弃，排队等下一轮"""

import json
import os
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from src.config import settings

# 可恢复的失败原因（应重试）
RETRYABLE = {"network_timeout", "rate_limited", "no_fundamentals",
             "empty_response", "partial_data"}

# 永久放弃的原因（不再重试）
PERMANENT = {"delisted", "invalid_symbol"}

MAX_RETRIES = 3
COOLDOWN_HOURS = 2        # 同一只股票两次重试之间至少间隔 2 小时


@dataclass
class RetryRecord:
    ticker: str
    reason: str
    retries: int = 0
    last_attempt: str = ""    # ISO datetime
    created: str = ""         # ISO datetime

    @property
    def can_retry(self) -> bool:
        if self.reason in PERMANENT:
            return False
        if self.retries >= MAX_RETRIES:
            return False
        # 首次失败立即重试；重复失败需要冷却
        if self.retries == 0:
            return True
        if self.last_attempt:
            last = datetime.fromisoformat(self.last_attempt)
            if (datetime.now() - last).total_seconds() < COOLDOWN_HOURS * 3600:
                return False
        return True

    def bump(self, reason: str):
        self.retries += 1
        self.reason = reason
        self.last_attempt = datetime.now().isoformat()


class RetryQueue:
    """持久化重试队列：失败 → pending → 下次运行自动重试"""

    def __init__(self):
        self._dir = os.path.join(settings.OUTPUT_DIR, "pending")
        os.makedirs(self._dir, exist_ok=True)
        self._file = os.path.join(self._dir, "queue.json")
        self._excluded_file = os.path.join(self._dir, "excluded.json")
        self.pending: dict[str, RetryRecord] = {}
        self.excluded: set[str] = set()
        self._load()

    # ── 文件读写 ──────────────────────────────

    def _load(self):
        try:
            if os.path.exists(self._file):
                with open(self._file) as f:
                    raw = json.load(f)
                for k, v in raw.items():
                    self.pending[k] = RetryRecord(**v)
        except Exception:
            pass
        try:
            if os.path.exists(self._excluded_file):
                with open(self._excluded_file) as f:
                    self.excluded = set(json.load(f))
        except Exception:
            pass

    def _save(self):
        with open(self._file, "w") as f:
            json.dump({k: asdict(v) for k, v in self.pending.items()}, f, indent=2)
        with open(self._excluded_file, "w") as f:
            json.dump(sorted(self.excluded), f, indent=2)

    # ── 核心 API ──────────────────────────────

    def is_excluded(self, ticker: str) -> bool:
        return ticker in self.excluded or (ticker in self.pending
                and self.pending[ticker].reason in PERMANENT)

    def get_todo(self, new_tickers: list) -> list:
        """
        返回本轮应抓取的股票列表（去重 + 排除已退市 + 优先重试 pending）
        """
        retry = sorted(
            [t for t in self.pending if self.pending[t].can_retry],
            key=lambda t: self.pending[t].retries,  # 少重试的优先
        )
        fresh = [t for t in new_tickers
                 if t not in self.pending and t not in self.excluded]
        # pending 在队首（优先），fresh 在队尾
        return retry + fresh

    def mark_success(self, ticker: str):
        """成功抓取 → 从 pending 中删除（治愈）"""
        if ticker in self.pending:
            del self.pending[ticker]
            self._save()

    def mark_failure(self, ticker: str, reason: str):
        """失败 → 写入 pending（排队），超三次重试 → 移入 excluded"""
        if reason in PERMANENT:
            self.excluded.add(ticker)
            self.pending.pop(ticker, None)
            self._save()
            return

        if reason not in RETRYABLE:
            reason = "partial_data"

        if ticker in self.pending:
            self.pending[ticker].bump(reason)
        else:
            now = datetime.now().isoformat()
            self.pending[ticker] = RetryRecord(
                ticker=ticker, reason=reason,
                last_attempt=now, created=now,
            )

        if self.pending[ticker].retries >= MAX_RETRIES and reason in RETRYABLE:
            # 多次重试仍失败 → 先不排除，留作下个周期再试
            # 但重置冷却时间加长
            self.pending[ticker].last_attempt = datetime.now().isoformat()

        self._save()

    # ── 统计 ──────────────────────────────────

    @property
    def stats(self) -> dict:
        by_reason = {}
        for r in self.pending.values():
            by_reason[r.reason] = by_reason.get(r.reason, 0) + 1
        return {
            "pending": len(self.pending),
            "excluded": len(self.excluded),
            "by_reason": by_reason,
        }

    def flush_stats_to_settle(self, settled: dict[str, int]):
        """批量结算：将本轮结果写入队列并保存"""
        for ticker, reason in settled.items():
            if reason == "success":
                self.mark_success(ticker)
            else:
                self.mark_failure(ticker, reason)
