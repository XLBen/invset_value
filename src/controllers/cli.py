"""CLI 控制器 —— 全球市场派发 + 进度 & 诊断 & 重试队列"""

import os
import shutil
import sys
import time

import pandas as pd

from src.config import settings
from src.core.export import export
from src.core.moat import analyze_top_n
from src.core.screener import print_preview, run_pipeline
from src.infrastructure.cache import detect_cache_date, load_cached, save_cache
from src.infrastructure.retry_queue import RetryQueue
from src.infrastructure.yfinance_client import (
    check_connectivity,
)
from src.infrastructure.yfinance_client import (
    fetch_all_stocks as yahoo_fetch,
)
from src.markets.registry import markets
from src.markets.ticker_lists import get_tickers

_TOTAL_STEPS = 5


def _header(text: str, step: int = 0):
    prefix = f"\n  [{step}/{_TOTAL_STEPS}] " if step else "\n"
    bar = "─" * 50
    print(f"\n{bar}\n{prefix}{text}\n{bar}")


def _ok(text: str = "完成"):
    print(f"      ✅ {text}")


def _warn(text: str):
    print(f"      ⚠️  {text}")


def _fail(text: str):
    print(f"      ❌ {text}")


def run(market_code: str = "us"):
    market = markets.get(market_code)
    if market is None:
        print(f"❌ 未知市场: {market_code}")
        print(f"   可用市场: {', '.join(markets.keys())}")
        print("   用法: python3 app.py [市场代码]")
        sys.exit(1)

    print("=" * 60)
    print(f"  📈 价值投资选股器 — {market.name}")
    print("=" * 60)

    ds_key = settings.DEEPSEEK_API_KEY
    t_total = time.monotonic()

    # ── Step 0: 交易日 & 队列 ──
    cache_date = detect_cache_date()
    queue = RetryQueue()

    print(f"\n📅 交易日期: {cache_date}")
    print(f"   市场: {market.name} ({market.code}) | 阈值 PE<{market.pe_max} | 市值≥{_fmt_cap(market.cap_min)}")
    _print_coverage_note(market)
    ai = "🟢 DeepSeek" if ds_key else "⚪ 跳过"
    print(f"   AI: {ai}")

    qs = queue.stats
    if qs["pending"] > 0:
        print(f"\n  📋 重试队列: {qs['pending']} 只待重试 | {qs['excluded']} 只永久排除")

    # ── Step 1: 数据获取 ──
    _header("数据获取", 1)
    t_start = time.monotonic()

    df = load_cached(cache_date, market.code)
    fresh_fetch = False
    if df is not None:
        _ok(f"缓存命中 ({cache_date})，{len(df)} 只")
    else:
        fresh_fetch = True
        if market.code == "hk":
            # 港股：akshare 拿全量 ticker（含小盘），再走 Yahoo 两阶段补基本面
            from src.infrastructure.akshare_client import fetch_all_stocks_hk as hk_fetch
            hk_raw = hk_fetch()
            if hk_raw:
                hk_tickers = [s["ticker"] for s in hk_raw if s.get("ticker")]
                _warn(f"港股 akshare 获取 {len(hk_tickers)} 只 ticker，走 Yahoo 补基本面")
                stocks = _yahoo_fetch_tickers(hk_tickers, market, queue, check_connectivity)
            else:
                _warn("港股 akshare 失败，回退到 Yahoo Finance + Wikipedia 成分股")
                stocks = _yahoo_fallback(market, queue, check_connectivity)
        elif market.use_akshare:
            from src.infrastructure.akshare_client import fetch_all_stocks as cn_fetch
            stocks = cn_fetch()
            if not stocks:
                _warn("akshare 失败，回退到 Yahoo Finance + Wikipedia 成分股")
                stocks = _yahoo_fallback(market, queue, check_connectivity)
        elif market.use_moex:
            from src.infrastructure.moex_client import fetch_all_stocks as ru_fetch
            stocks = ru_fetch()
        else:
            stocks = _yahoo_fallback(market, queue, check_connectivity)

        if not stocks:
            _fail("0 只数据")
            sys.exit(1)

        df = pd.DataFrame(stocks)
        df.attrs["total_fetched"] = len(stocks)

        # cn: baostock 两阶段补基础面（Phase1 基础 → Phase2 深度仅入围）
        if market.code == "cn" and market.use_akshare:
            from src.infrastructure.financials import (
                fetch_financials_bs_phase1,
                fetch_financials_bs_phase2,
            )
            fetch_financials_bs_phase1(market, stocks)
            df = pd.DataFrame(stocks)

        save_cache(df, cache_date, market.code)
        _ok(f"获取 {len(stocks)} 只")

    t_elapsed = time.monotonic() - t_start
    print(f"      ⏱  耗时 {t_elapsed:.0f}s")

    # ── Step 2: 五算法估值与入选 ──
    _header("五算法估值（E/P收益/PB-ROE/PEG/Graham/EPV，任一达标即入选）", 2)
    result = run_pipeline(df, market)
    if result[0] is None or len(result[0]) == 0:
        _fail("无股票满足任一算法买入条件")
        sys.exit(1)

    # 非cn: 候选股补填财报（Phase2，仅对通过估值初筛的股票，三表并行）。仅全新抓取时执行。
    if fresh_fetch and (market.code == "hk" or (not market.use_akshare and not market.use_moex)):
        from src.infrastructure.yfinance_client import enrich_all_financials
        passing = result[1]
        passing_tickers = set(passing["ticker"].tolist()) if passing is not None else set()
        if passing_tickers:
            target_stocks = [s for s in df.to_dict("records") if s["ticker"] in passing_tickers]
            if target_stocks:
                enrich_all_financials(target_stocks, market)
                # 将补填结果合并回全量 df（保留完整宇宙），保存缓存
                enriched_map = {s["ticker"]: s for s in target_stocks}
                records = df.to_dict("records")
                for rec in records:
                    if rec["ticker"] in enriched_map:
                        rec.update({k: v for k, v in enriched_map[rec["ticker"]].items() if k not in ("ticker", "name", "price")})
                df = pd.DataFrame(records)
                df.attrs["total_fetched"] = len(df)
                save_cache(df, cache_date, market.code)
                result = run_pipeline(df, market)
                if result[0] is None or len(result[0]) == 0:
                    _fail("补填财报后无股票满足买入条件")
                    sys.exit(1)

    # cn: 深度补填（仅对通过估值初筛的股票），然后重跑一次筛选以获得完整 F-Score
    if fresh_fetch and market.code == "cn" and market.use_akshare:
        all_scored = result[1]
        passing_tickers = set(all_scored["ticker"].tolist()) if all_scored is not None else set()
        if passing_tickers:
            from src.infrastructure.financials import fetch_financials_bs_phase2
            stocks_records = df.to_dict("records")
            fetch_financials_bs_phase2(market, stocks_records, passing_tickers)
            df = pd.DataFrame(stocks_records)
            df.attrs["total_fetched"] = len(df)
            result = run_pipeline(df, market)
            if result[0] is None or len(result[0]) == 0:
                _fail("深度补填后无股票满足买入条件")
                sys.exit(1)

    df = result[0]
    _ok(f"{len(df)} 只入选")

    # ── Step 3: AI ──
    _header(f"AI 护城河分析（Top {settings.TOP_N}，悲观视角）", 3)
    if not ds_key:
        _warn("跳过")
        moat_results = {r["ticker"]: "（未配置 API Key）" for _, r in df.head(settings.TOP_N).iterrows()}
    else:
        t_ai = time.monotonic()
        moat_results = analyze_top_n(df, market=market.code)
        _ok(f"{len(moat_results)} 只完成，{time.monotonic() - t_ai:.0f}s")

    # ── Step 4: 导出 ──
    _header("导出", 4)
    try:
        excel_path, _ = export(df, moat_results, market=market.code, market_name=market.name)
        _ok(f"{os.path.basename(excel_path)}")
    except Exception as e:
        _fail(f"导出失败: {e}")
        sys.exit(1)

    # ── Step 5: 预览 ──
    _header("结果预览", 5)
    print_preview(df, moat_results)

    # ── 总结 ──
    t_total = time.monotonic() - t_total
    qs = queue.stats
    print(f"\n⏱  总耗时: {t_total:.0f}s ({t_total/60:.1f}min)")

    if qs["pending"] > 0:
        print(f"📋 重试队列: {qs['pending']} 只待下次重试")
    if qs["excluded"] > 0:
        print(f"🏚️  永久排除: {qs['excluded']} 只")

    print(f"\n💡 启动前端:  python3 app.py {market.code} --serve")


def _fmt_cap(cap: float) -> str:
    if cap >= 1e12:
        return f"¥{cap/1e12:.0f}兆"
    if cap >= 1e11:
        return f"¥{cap/1e11:.0f}千亿"
    if cap >= 1e9:
        return f"${cap/1e9:.0f}B"
    return f"${cap/1e6:.0f}M"


def _print_coverage_note(market) -> None:
    """标注市场覆盖范围：全量 vs 指数成分（无免费全量源的市场）"""
    full = {"cn", "us", "hk"}
    if market.code in full:
        detail = {
            "cn": "全量 A 股（akshare，含小盘）",
            "us": f"全量美股（NASDAQ 预筛，ticker 市值≥{settings.TICKER_CAP_MIN.get('us', 1e9)/1e8:.0f}亿，分级抓取含小盘）",
            "hk": "全量港股（akshare，含小盘）",
        }[market.code]
        print(f"   📡 覆盖: {detail}")
    else:
        srcs = [s[0] for s in market.sources] if market.sources else (market.wiki_pages if market.wiki_pages else [])
        n = len(srcs)
        print(f"   ⚠️  覆盖: 仅指数成分（{', '.join(srcs[:3])}{' 等' if n > 3 else ''}）。无免费全量源，小盘未纳入")


def _yahoo_fallback(market, queue, connectivity_check) -> list:
    """Yahoo Finance 通用数据获取"""
    if not connectivity_check():
        print("  → Yahoo 被限流 | 网络不通")
        sys.exit(1)

    tickers = get_tickers(market)
    if len(tickers) < 20:
        _fail(f"股票列表仅 {len(tickers)} 只")
        sys.exit(1)

    return _yahoo_fetch_tickers(tickers, market, queue, connectivity_check)


def _yahoo_fetch_tickers(tickers, market, queue, connectivity_check) -> list:
    """对指定 ticker 列表执行 Yahoo 两阶段抓取（先 info，后续 Phase2 补财报）"""
    if not connectivity_check():
        print("  → Yahoo 被限流 | 网络不通")
        sys.exit(1)

    todo = queue.get_todo(tickers)
    return yahoo_fetch(todo, queue=queue, market=market, enrich=False)


def clean(market_code: str = "us"):
    if market_code == "all":
        path = settings.OUTPUT_DIR
        label = "所有市场"
    else:
        path = os.path.join(settings.OUTPUT_DIR, market_code)
        label = market_code

    if not os.path.exists(path):
        print(f"📂 {label} 数据目录不存在，无需清理")
        return

    shutil.rmtree(path)
    print(f"🗑️  已清除 {label} 数据: {path}")
    print(f"💡 现在可以重新抓取: python3 app.py {market_code if market_code != 'all' else 'us'}")
