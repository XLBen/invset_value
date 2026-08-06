"""Web API 路由处理"""

import json
import math
import os
import urllib.parse

from src.config import settings
from src.core.moat import analyze_cached
from src.infrastructure.ai_cache import AiCache


def _clean(obj):
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clean(v) for v in obj]
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def load_data(market: str = "us") -> dict:
    json_path = os.path.join(settings.OUTPUT_DIR, market, "data.json")
    if not os.path.exists(json_path):
        return {"error": f"data.json not found for {market}. Run the screener first."}
    with open(json_path, encoding="utf-8") as f:
        return _clean(json.load(f))


def handle_data(market: str = "us") -> dict:
    return load_data(market)


def handle_health() -> dict:
    return {"status": "ok"}


def handle_analyze(query_string: str, market: str = "us") -> dict:
    qs = urllib.parse.parse_qs(query_string)
    ticker = qs.get("ticker", [None])[0]
    if not ticker:
        return {"error": "Missing ticker parameter"}
    if not settings.DEEPSEEK_API_KEY:
        return {"error": "DEEPSEEK_API_KEY not configured"}

    data = load_data(market)
    stock_info = next((s for s in data.get("stocks", []) if s.get("ticker") == ticker.upper()), None)
    if not stock_info:
        return {"error": f"Stock {ticker} not found"}

    try:
        result = analyze_cached(
            market, AiCache(),
            stock_info["ticker"],
            stock_info.get("name", ticker),
            stock_info.get("industry", ""),
            stock_info.get("pe"),
            stock_info.get("pb"),
            stock_info.get("roe"),
            stock_info.get("revenue_growth"),
            stock_info.get("earnings_growth"),
        )
        return {"ticker": ticker.upper(), "result": result}
    except Exception as e:
        return {"error": str(e)}
