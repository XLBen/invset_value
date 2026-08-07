"""Yahoo Finance 数据仓库 —— TLS伪装 + 堆式延迟重试（指数退避+抖动）+ 探活止损 + 死信"""

import heapq
import logging
import random
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import yfinance as yf

from src.config import settings
from src.core.models import make_stock
from src.infrastructure.backoff import exponential_backoff
from src.infrastructure.financials import _progress, candidate_floor, fetch_yf_financials
from src.infrastructure.ratelimit import RateLimiter

warnings.filterwarnings("ignore")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
logging.getLogger("urllib3").setLevel(logging.CRITICAL)

# ── curl_cffi 导入（失败则降级为普通 requests） ──────────────────────────────
try:
    from curl_cffi import requests as curl_requests
    HAS_CURL_CFFI = True
except ImportError:
    import requests as curl_requests  # type: ignore[no-redef]
    HAS_CURL_CFFI = False

FULL_FETCH_BATCH = 5
PROBE_TICKER = "AAPL"
PROBE_COOLDOWN = 60
MAX_PROBE_ATTEMPTS = 2

PERMANENT = {"delisted", "invalid_symbol"}

# ── 真实浏览器 User-Agent 池（Chrome 120-122 / Safari 17 / Edge） ─────────
USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
]

# ── 线程本地 Session（连接复用 + Cookie 累积） ─────────────────────────────
_session_local = threading.local()

# ── 代理池（延迟解析） ─────────────────────────────────────────────────────
_proxy_list: list[str] = []
_proxy_parsed = False


def _parse_proxies():
    global _proxy_list, _proxy_parsed
    if _proxy_parsed:
        return
    raw = settings.YAHOO_PROXIES
    if raw:
        _proxy_list = [p.strip() for p in raw.split(",") if p.strip()]
    _proxy_parsed = True


def _make_browser_session(proxy: str | None = None):
    """创建伪装成 Chrome 的请求 Session（TLS 指纹 + 随机 UA + 完整请求头）"""
    if HAS_CURL_CFFI:
        sess: Any = curl_requests.Session()
        sess.impersonate = "chrome120"
        sess.timeout = 15
    else:
        sess = curl_requests.Session()

    sess.headers.update({
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "Cache-Control": "max-age=0",
        "Sec-Ch-Ua": '"Not A(Brand";v="99", "Google Chrome";v="121", "Chromium";v="121"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"macOS"',
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
        "DNT": "1",
        "Connection": "keep-alive",
    })

    if proxy:
        sess.proxies = {"http": proxy, "https": proxy}

    return sess


def _pick_proxy() -> str | None:
    """从代理池随机选一个，无代理则返回 None"""
    _parse_proxies()
    if _proxy_list:
        return random.choice(_proxy_list)
    return None


def _warmup_session(sess) -> None:
    """预热：访问 Yahoo 首页积累 Cookie"""
    try:
        sess.get("https://finance.yahoo.com/", timeout=5)
    except Exception:
        pass


def _get_thread_session():
    """获取/创建当前线程的伪装 session（含预热）"""
    if not hasattr(_session_local, "session"):
        proxy = _pick_proxy()
        sess = _make_browser_session(proxy)
        _warmup_session(sess)
        _session_local.session = sess
    return _session_local.session


# ── 公共接口 ────────────────────────────────────────────────────────────────

def _norm_dy(val, trailing_annual=None) -> float | None:
    """股息率(%): trailingAnnualDividendYield 恒为小数 → ×100；缺失时用 dividendYield（已是百分比）"""
    if trailing_annual is not None and trailing_annual > 0:
        return round(trailing_annual * 100, 2)
    if val is not None and val > 0:
        return round(val, 2)
    return None


def check_connectivity() -> bool:
    """检查 Yahoo Finance 是否连通"""
    print("\n🔗 检测 Yahoo Finance 连通性...")
    try:
        sess = _get_thread_session()
        test = yf.Ticker("AAPL", session=sess).info
        if not test or test.get("regularMarketPrice") is None:
            raise RuntimeError("数据异常")
        print(f"   ✅ 连接正常 (AAPL = ${test.get('regularMarketPrice')})")
        return True
    except yf.exceptions.YFRateLimitError:
        print("   ❌ Yahoo Finance 已限流，请等待 15-30 分钟后重试")
        return False
    except Exception as e:
        print(f"   ⚠️  连接异常: {e}")
        return False


def _probe() -> bool:
    """探活：请求 AAPL 验证是否还能访问"""
    try:
        sess = _get_thread_session()
        info = yf.Ticker(PROBE_TICKER, session=sess).info
        return bool(info and info.get("regularMarketPrice"))
    except Exception:
        return False


# ── 指数退避 + 抖动：见 src.infrastructure.backoff ─────────────────────────────


def fetch_one(ticker: str, market=None, limiter=None, enrich: bool = True) -> tuple:
    """
    抓取单只股票基本面（info + 候选股的财报）。
    enrich=True: 内联抓取财报（旧行为，兼容）; enrich=False: 仅返回基础数据。
    返回 (stock_dict | None, reason | None)
    """
    try:
        sess = _get_thread_session()
        stock = yf.Ticker(ticker, session=sess)
        if limiter:
            limiter.acquire()
        info = stock.info

        if not info:
            return None, "empty_response"

        price_key = info.get("regularMarketPrice")
        if price_key is None:
            meaningful = {"shortName", "longName", "symbol", "quoteType"}
            if len(info) <= len(meaningful):
                return None, "invalid_symbol"
            return None, "no_fundamentals"

        price = info.get("currentPrice") or price_key or info.get("previousClose", 0)
        if price <= 0:
            return None, "no_price"

        market_cap = info.get("marketCap") or 0
        is_low_cap = market_cap < settings.MIN_MARKET_CAP

        eps = info.get("trailingEps")
        is_negative_eps = eps is not None and eps <= 0

        pe = info.get("trailingPE")
        pe_val = round(pe, 2) if pe and 0 < pe < settings.MAX_PE else None
        pb = info.get("priceToBook")
        pb_val = round(pb, 2) if pb and pb > 0 else None
        roe = info.get("returnOnEquity")
        roe_val = round(roe * 100, 2) if roe else None
        peg = info.get("pegRatio")
        peg_val = round(peg, 2) if peg and peg > 0 else None
        bv = info.get("bookValue")
        bvps_val = round(bv, 2) if bv and bv > 0 else None

        s = make_stock(
            ticker=ticker,
            name=info.get("shortName") or info.get("longName") or ticker,
            price=price, market_cap=market_cap,
            eps=eps if eps and eps > 0 else (0.01 if eps is None else eps),
            sector=info.get("sector") or "Other",
            industry=info.get("industry") or "Other",
            pe=pe_val, pb=pb_val, peg=peg_val, bvps=bvps_val, roe=roe_val,
            div_yield=_norm_dy(info.get("dividendYield"), info.get("trailingAnnualDividendYield")),
            revenue_growth=round(info["revenueGrowth"] * 100, 2) if info.get("revenueGrowth") else None,
            earnings_growth=round(info["earningsGrowth"] * 100, 2) if info.get("earningsGrowth") else None,
            debt_to_equity=round(d, 2) if (d := info.get("debtToEquity")) else None,
            current_ratio=round(c, 2) if (c := info.get("currentRatio")) else None,
            profit_margin=round(p * 100, 2) if (p := info.get("profitMargins")) else None,
            beta=round(b, 2) if (b := info.get("beta")) else None,
            low_52w=info.get("fiftyTwoWeekLow"),
            high_52w=info.get("fiftyTwoWeekHigh"),
        )

        reason = "success"
        if market_cap < settings.SMALL_CAP_TIER2:
            reason = "micro_cap"
        elif is_low_cap:
            reason = "low_cap"
        elif is_negative_eps:
            reason = "negative_eps"

        # 分级补财报:
        #  大盘股(≥100亿): 完整补财报
        #  小盘股(3-100亿): 快筛 PE/ROE → 达标才补财报（控制抓取成本）
        #  微盘股(<3亿): 不补财报
        if enrich and market is not None and market_cap is not None:
            if market_cap >= settings.SMALL_CAP_MAX:
                s.update(fetch_yf_financials(stock, info, limiter))
            elif market_cap >= settings.SMALL_CAP_TIER2:
                pe = info.get("trailingPE")
                roe = info.get("returnOnEquity")
                roe_pct = roe * 100 if roe else None
                pe_ok = pe is not None and 0 < pe < settings.SMALL_CAP_PE_LIMIT
                roe_ok = roe_pct is not None and roe_pct >= settings.SMALL_CAP_ROE_LIMIT
                if pe_ok and roe_ok:
                    s.update(fetch_yf_financials(stock, info, limiter))
                else:
                    s["_skipped_quick"] = True

        return s, reason

    except yf.exceptions.YFRateLimitError:
        return None, "rate_limited"
    except Exception as e:
        msg = str(e).lower()
        if "timeout" in msg or "timed out" in msg:
            return None, "network_timeout"
        return None, "empty_response"


def enrich_all_financials(stocks: list, market=None) -> list:
    """第二阶段：对候选股批量补填财报（info 已抓取，只补三表）。并发 + 进度条。
    直接原地更新传入的 stock dict，返回同一 list（含成功标记 '_fin_ok'）。"""
    if not stocks or market is None:
        return stocks

    floor = candidate_floor(market)
    candidates = [s for s in stocks if s.get("market_cap") and s["market_cap"] >= floor]
    if not candidates:
        return stocks

    limiter = RateLimiter(settings.REQUESTS_PER_SEC, jitter=settings.YAHOO_PROXY_JITTER)
    total = len(candidates)
    done = 0
    fails: dict[str, int] = {}
    t0 = time.monotonic()

    print(f"\n  📊 补填财报(Phase2): {total} 只候选（市值≥{floor/1e9:.0f}B）", flush=True)

    def _should_enrich(s) -> bool:
        """分级快筛: 大盘股必补; 小盘股 PE/ROE 达标才补; 微盘/快筛淘汰不补"""
        cap = s.get("market_cap") or 0
        if cap >= settings.SMALL_CAP_MAX:
            return True
        if cap < settings.SMALL_CAP_TIER2:
            return False
        pe = s.get("pe")
        roe = s.get("roe")
        if pe is not None and not (0 < pe < settings.SMALL_CAP_PE_LIMIT):
            return False
        if roe is not None and roe < settings.SMALL_CAP_ROE_LIMIT:
            return False
        return True

    def _enrich_one(s):
        ticker = s["ticker"]
        if not _should_enrich(s):
            s["_skipped_quick"] = True
            return "已跳过(小盘快筛)"
        try:
            sess = _get_thread_session()
            stock = yf.Ticker(ticker, session=sess)
            fin = fetch_yf_financials(stock, s, limiter)
            if fin:
                s.update(fin)
                s["_fin_ok"] = True
                return "ok"
            return "无数据"
        except yf.exceptions.YFRateLimitError:
            return "Yahoo限流"
        except Exception as e:
            msg = str(e).lower()
            return "网络超时" if ("timeout" in msg or "timed out" in msg) else "空响应"

    with ThreadPoolExecutor(max_workers=settings.MAX_WORKERS_YAHOO) as ex:
        futures = {ex.submit(_enrich_one, s): s for s in candidates}
        for f in as_completed(futures):
            result = f.result()
            done += 1
            if result != "ok":
                fails[result] = fails.get(result, 0) + 1
            if done % 10 == 0 or done == total:
                _progress(done, total, "补填财报", fails, time.monotonic() - t0)

    print("", flush=True)
    if fails:
        parts = " ".join(f"{k}×{v}" for k, v in sorted(fails.items(), key=lambda x: -x[1]))
        print(f"   ⚠️  补填完成: {total - sum(fails.values())}/{total} 成功（{parts}）")
    else:
        print(f"   ✅ 补填完成: {total}/{total} 成功")
    return stocks


def fetch_all_stocks(tickers: list, queue=None, market=None, enrich: bool = True) -> list:
    """
    堆式延迟重试抓取：
      - 失败按「指数退避+抖动」回堆尾，单次运行内自动重试（无需手动再跑）
      - 永久失败 / 超过 MAX_ATTEMPTS → 死信
      - 终止三条件：堆空（全部完成）| 时间预算到点 | 探活确认封 IP
      - 退出时剩余任务自动存盘，下次运行自动续跑
    queue 是 RetryQueue 实例（可选），用于持久化。
    enrich=True: 候选股内联补财报; enrich=False: 仅抓 info（财报由 enrich_all_financials 单独补）。
    """
    total = len(tickers)
    limiter = RateLimiter(settings.REQUESTS_PER_SEC, jitter=settings.YAHOO_PROXY_JITTER)

    heap: list = []
    now = time.monotonic()
    for t in tickers:
        heapq.heappush(heap, (now, 0, t, "new"))

    results = []
    ok_reasons: dict[str, str] = {}
    dlq: dict[str, str] = {}
    fail_reasons: dict[str, int] = {}
    n_screened = 0
    consecutive_fails = 0
    fetched_since_probe = 0
    settled = 0
    retry_pool = 0
    start = time.monotonic()

    batch_min = 2
    batch_max = max(3, FULL_FETCH_BATCH - 1)

    print(f"\n📊 准备抓取 {total} 只股票（失败自动重试: 指数退避+抖动）")
    print(f"   ({settings.MAX_WORKERS_YAHOO}线程/{settings.REQUESTS_PER_SEC}req/s, "
          f"预算 {settings.RUN_TIME_BUDGET}s, 每只最多 {settings.MAX_ATTEMPTS} 次尝试)")
    if HAS_CURL_CFFI:
        print(f"   🛡️  TLS 伪装: chrome120 | UA 池: {len(USER_AGENTS)}")
    if _proxy_list:
        print(f"   🌐 代理池: {len(_proxy_list)} 个")
    else:
        print("   ⚠️  直连模式（建议配置 YAHOO_PROXIES 降低封禁风险）")

    while heap:
        now = time.monotonic()

        if now - start >= settings.RUN_TIME_BUDGET:
            print(f"\n  ⏱ 时间预算 {settings.RUN_TIME_BUDGET}s 到点，剩余 {len(heap)} 只自动存盘，下次运行自动续跑")
            break

        batch_n = random.randint(batch_min, batch_max) if settings.YAHOO_BATCH_JITTER else FULL_FETCH_BATCH
        batch_n = min(batch_n, len(heap))

        ready: list = []
        while len(ready) < batch_n and heap and heap[0][0] <= now:
            item = heapq.heappop(heap)
            if item[3] != "new":
                retry_pool -= 1
            ready.append(item)

        if not ready:
            wait = max(0.1, min(heap[0][0] - now, 30.0))
            print(f"  ⏳ 退避冷却: 最早可重试 {heap[0][0] - now:.0f}s 后（{len(heap)} 只待重试）")
            time.sleep(wait)
            continue

        batch = [t for (_, _, t, _) in ready]
        batch_results = _run_batch(batch, limiter, market, enrich)

        for (_, attempts, t, _) in ready:
            r, reason = batch_results[t]
            fetched_since_probe += 1
            if r is not None:
                results.append(r)
                ok_reasons[t] = reason or "success"
                settled += 1
                if reason in ("low_cap", "negative_eps"):
                    n_screened += 1
                consecutive_fails = 0
            else:
                fail_reasons[reason] = fail_reasons.get(reason, 0) + 1
                consecutive_fails += 1
                if reason in PERMANENT or attempts + 1 >= settings.MAX_ATTEMPTS:
                    dlq[t] = reason
                    settled += 1
                else:
                    retry_pool += 1
                    backoff = exponential_backoff(
                        attempts + 1,
                        base=settings.RETRY_BACKOFF_BASE,
                        cap=settings.RETRY_BACKOFF_CAP,
                        jitter=settings.RETRY_JITTER,
                    )
                    heapq.heappush(heap, (time.monotonic() + backoff, attempts + 1, t, reason))

        label = "下载基础数据" if not enrich else "抓取数据"
        fails: dict[str, int] = {}
        for k, v in fail_reasons.items():
            label_key = {"network_timeout": "超时", "invalid_symbol": "无效", "empty_response": "空响应",
                         "rate_limited": "限流"}.get(k, k)
            fails[label_key] = fails.get(label_key, 0) + v
        _progress(settled, total, label, fails, time.monotonic() - start)

        if settled % 250 == 0:
            _print_fail_breakdown(fail_reasons)

        if fetched_since_probe >= settings.PROBE_INTERVAL or consecutive_fails >= settings.AUTO_PAUSE_THRESHOLD:
            fetched_since_probe = 0
            if not _probe():
                print(f"  ⚠️  探活 AAPL 失败，IP 可能被封，冷却 {PROBE_COOLDOWN}s ...")
                time.sleep(PROBE_COOLDOWN)
                recovered = False
                for attempt in range(MAX_PROBE_ATTEMPTS):
                    if _probe():
                        recovered = True
                        print("  ✅ 恢复连通，继续抓取")
                        break
                    if attempt < MAX_PROBE_ATTEMPTS - 1:
                        time.sleep(PROBE_COOLDOWN)
                if not recovered:
                    print("\n  ⛔ 止损退出: Yahoo 持续限流，无法恢复")
                    break
            consecutive_fails = 0

    if queue:
        for t, _reason in ok_reasons.items():
            queue.mark_success(t)
        for t, reason in dlq.items():
            queue.mark_failure(t, reason)
        for (_, _, t, reason) in heap:
            if reason != "new":
                queue.mark_failure(t, reason)

    line = "─" * 45
    print(f"\n{line}")
    print(f"  抓取完成: {total} 请求")
    reasons: dict[str, int] = {}
    for reason in ok_reasons.values():
        reasons[reason or "success"] = reasons.get(reason or "success", 0) + 1
    for reason in dlq.values():
        reasons[reason] = reasons.get(reason, 0) + 1
    for (_, _, _, reason) in heap:
        if reason != "new":
            reasons[reason] = reasons.get(reason, 0) + 1
    for reason, count in sorted(reasons.items(), key=lambda x: -x[1]):
        print(f"     {_icon(reason)} {_label(reason):12s} {count:>5} 只")
    print(f"     {line[:18]}")
    print(f"     进入估值: {len(results)}/{total} ({len(results) * 100 // total if total else 0}%)")

    leftover = sum(1 for (_, _, _, reason) in heap if reason != "new")
    if leftover:
        print(f"     🔁 剩余 {leftover} 只已存盘，下次运行自动续跑")
    if dlq:
        print(f"     🏚️  死信 {len(dlq)} 只（永久失败或重试耗尽）")

    return results


def _run_batch(batch: list, limiter, market=None, enrich: bool = True) -> dict:
    """线程池跑一批，返回 {ticker: (result, reason)}（按 ticker 对齐，不依赖完成顺序）"""
    def _one(ticker):
        try:
            return fetch_one(ticker, market=market, limiter=limiter, enrich=enrich)
        except yf.exceptions.YFRateLimitError:
            return None, "rate_limited"
        except Exception:
            return None, "network_timeout"

    out = {}
    with ThreadPoolExecutor(max_workers=settings.MAX_WORKERS_YAHOO) as ex:
        futures = {ex.submit(_one, t): t for t in batch}
        for f in as_completed(futures):
            t = futures[f]
            out[t] = f.result()
    return out


def _print_fail_breakdown(fail_reasons: dict):
    if not fail_reasons:
        return
    parts = " ".join(f"{_label(k)}×{v}" for k, v in sorted(fail_reasons.items(), key=lambda x: -x[1]))
    print(f"    📈 累计真失败原因: {parts}")


def _icon(reason: str) -> str:
    return {
        "success": "✅",  "invalid_symbol": "🏚️",  "no_price": "💀",
        "low_cap": "📉",  "negative_eps": "🔻",    "no_fundamentals": "👻",
        "rate_limited": "⚡", "network_timeout": "🌐", "empty_response": "📭",
        "partial_data": "🧩", "delisted": "⚰️", "micro_cap": "🔬",
    }.get(reason, "❓")


def _label(reason: str) -> str:
    return {
        "success": "成功", "invalid_symbol": "无效/退市", "no_price": "无价格",
        "low_cap": "市值不足(选股排除)", "negative_eps": "亏损(选股排除)",
        "no_fundamentals": "无基本面", "rate_limited": "Yahoo限流",
        "network_timeout": "网络超时", "empty_response": "空响应",
        "partial_data": "数据不全", "delisted": "已退市", "micro_cap": "微盘(<3亿)",
    }.get(reason, reason)
