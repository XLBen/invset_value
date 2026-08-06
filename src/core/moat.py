"""AI 护城河分析服务 —— DeepSeek 结构化输出（带持久化缓存，避免重复付费）"""

from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from src.config import settings
from src.infrastructure.ai_cache import AiCache

PROMPT_TEMPLATE = """分析 {name}（{ticker}）的护城河。行业: {industry}，PE:{pe} PB:{pb} ROE:{roe}%，收入增长:{revenue_growth}% 盈利增长:{earnings_growth}%。

按以下格式严格输出（每行一条，不要加任何额外文字）：

护城河：{name}的核心护城河是什么类型（品牌溢价/成本优势/转换成本/网络效应/技术壁垒/牌照壁垒），现状如何？
护城河强度：高/中高/中/弱（判断标准：无竞对→高，竞对弱→中高，竞对相当→中，竞对更强→弱）
优势：相比同行最突出的一个优势（限15字）
劣势：最致命的一个短板（限15字）"""

SYSTEM_PROMPT = """你是一个审慎的企业分析师。输出必须严格遵循指定格式，每行一条，不加任何前缀、后缀或空行。强度评级只允许：高、中高、中、弱 四个选项。优势劣势各限15字。"""


def analyze_one(ticker, name, industry, pe, pb, roe, revenue_growth, earnings_growth) -> str:
    """调用 DeepSeek 分析单只股票（无缓存，供上层 use）。"""
    prompt = PROMPT_TEMPLATE.format(
        name=name, ticker=ticker, industry=industry,
        pe=pe, pb=pb, roe=roe,
        revenue_growth=revenue_growth, earnings_growth=earnings_growth,
    )
    try:
        resp = requests.post(
            "https://api.deepseek.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}",
                     "Content-Type": "application/json"},
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 300,
                "temperature": 0.3,
            },
            timeout=30,
        )
        content = resp.json()["choices"][0]["message"]["content"]
        return _normalize(content)
    except Exception as e:
        return f"分析失败: {e}"


def analyze_cached(market: str, cache: AiCache, ticker, name, industry,
                   pe, pb, roe, revenue_growth, earnings_growth) -> str:
    """带缓存的分析：当日命中直接返回，否则调用 API 并写缓存。"""
    hit = cache.get(market, ticker)
    if hit is not None:
        return hit
    result = analyze_one(ticker, name, industry, pe, pb, roe,
                         revenue_growth, earnings_growth)
    cache.set(market, ticker, result)
    return result


def _normalize(text: str) -> str:
    """确保输出格式的一致性"""
    lines = text.strip().split("\n")
    cleaned = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        for prefix in ("护城河：", "护城河强度：", "优势：", "劣势："):
            if prefix in line and not line.startswith(prefix):
                line = prefix + line.split(prefix, 1)[-1]
        cleaned.append(line)
    return "\n".join(cleaned)


def analyze_top_n(df, top_n=None, market: str = "us") -> dict:
    if not settings.DEEPSEEK_API_KEY:
        return _placeholder(df, top_n)

    top_n = top_n or settings.TOP_N
    top_stocks = df.head(top_n)
    cache = AiCache()
    print(f"\n🤖 AI护城河分析（悲观视角）—— DeepSeek ({top_n}只)...")
    print("-" * 60)

    # 命中缓存的行直接取用，未命中才并发调 API
    results = {}
    to_fetch = []
    for _, row in top_stocks.iterrows():
        hit = cache.get(market, row["ticker"])
        if hit is not None:
            results[row["ticker"]] = hit
            print(f"  💾 {row['ticker']}: 缓存命中")
        else:
            to_fetch.append(row)

    if to_fetch:
        with ThreadPoolExecutor(max_workers=settings.MAX_WORKERS_AI) as executor:
            futures = {}
            for row in to_fetch:
                f = executor.submit(
                    analyze_cached, market, cache,
                    row["ticker"], row["name"], row["industry"],
                    row["pe"], row["pb"], row["roe"],
                    row.get("revenue_growth"), row.get("earnings_growth"),
                )
                futures[f] = row["ticker"]

            for future in as_completed(futures):
                ticker = futures[future]
                try:
                    result = future.result()
                    results[ticker] = result
                    print(f"  ✅ {ticker}: {result[:60]}...")
                except Exception as e:
                    results[ticker] = f"分析失败: {e}"
                    print(f"  ❌ {ticker}: {e}")

    print("-" * 60)
    return results


def _placeholder(df, top_n=None):
    top_n = top_n or settings.TOP_N
    results = {}
    for _, row in df.head(top_n).iterrows():
        results[row["ticker"]] = "（未配置 DEEPSEEK_API_KEY）"
    return results
