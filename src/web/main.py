"""FastAPI Web 应用 —— 结果阅读器

替换 v1 的 http.server（存在目录遍历漏洞，可泄露项目根 .env）。
本实现：
  - 静态文件仅服务 templates/viewer.html 与 output/ 白名单子路径
  - /api/analyze 带 IP 限流 + 复用 AI 持久化缓存
  - 纯函数 create_app(market) 便于测试
"""

import json
import os
import urllib.parse
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from src.config import settings
from src.core.moat import analyze_cached
from src.infrastructure.ai_cache import AiCache
from src.web.ratelimit import IPRateLimiter

_PROJECT_ROOT = Path(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_VIEWER = _PROJECT_ROOT / "templates" / "viewer.html"
_OUTPUT_BASE = Path(settings.OUTPUT_DIR).resolve()


def _clean(obj):
    import math

    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clean(v) for v in obj]
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


def load_data(market: str) -> dict:
    """加载指定市场的 data.json。"""
    fp = _OUTPUT_BASE / market / "data.json"
    if not fp.exists():
        return {"error": f"data.json not found for {market}. Run the screener first."}
    with open(fp, encoding="utf-8") as f:
        return _clean(json.load(f))


def _safe_output_path(raw: str) -> Path | None:
    """安全解析 /output/ 下的文件路径：拒绝目录遍历。"""
    candidate = (_OUTPUT_BASE / raw).resolve()
    if candidate.is_relative_to(_OUTPUT_BASE) and candidate.exists() and candidate.is_file():
        return candidate
    return None


def create_app(market: str = "us") -> FastAPI:
    app = FastAPI(title="价值投资 · 错杀股阅读器", docs_url=None, redoc_url=None)
    limiter = IPRateLimiter()

    @app.get("/", response_class=HTMLResponse)
    def index():
        if not _VIEWER.exists():
            raise HTTPException(404, "viewer.html not found")
        return FileResponse(_VIEWER)

    @app.get("/viewer.html", response_class=HTMLResponse)
    def viewer():
        if not _VIEWER.exists():
            raise HTTPException(404, "viewer.html not found")
        return FileResponse(_VIEWER)

    @app.get("/output/{raw_path:path}")
    def output_file(raw_path: str):
        fp = _safe_output_path(raw_path)
        if fp is None:
            raise HTTPException(404, "not found")
        return FileResponse(fp)

    @app.get("/api/data")
    def api_data(market_param: str | None = None):
        return load_data(market_param or market)

    @app.get("/api/health")
    def api_health():
        return {"status": "ok"}

    @app.get("/api/analyze")
    def api_analyze(request: Request, ticker: str = ""):
        return _analyze(request, ticker)

    @app.post("/api/analyze")
    def api_analyze_post(request: Request, ticker: str = ""):
        return _analyze(request, ticker)

    def _analyze(request: Request, ticker: str):
        ticker = urllib.parse.unquote(ticker).strip().upper()
        if not ticker:
            return JSONResponse({"error": "Missing ticker parameter"})
        if not settings.DEEPSEEK_API_KEY:
            return JSONResponse({"error": "DEEPSEEK_API_KEY not configured"})

        client_ip = request.client.host if request.client else "unknown"
        wait = limiter.allow(client_ip)
        if wait > 0:
            return JSONResponse(
                {"error": f"rate limited, retry in {wait:.0f}s"},
                status_code=429,
            )

        data = load_data(market)
        stock_info = next(
            (s for s in data.get("stocks", []) if s.get("ticker") == ticker), None
        )
        if not stock_info:
            return JSONResponse({"error": f"Stock {ticker} not found"}, status_code=404)

        try:
            result = analyze_cached(
                market, AiCache(), stock_info["ticker"],
                stock_info.get("name", ticker), stock_info.get("industry", ""),
                stock_info.get("pe"), stock_info.get("pb"), stock_info.get("roe"),
                stock_info.get("revenue_growth"), stock_info.get("earnings_growth"),
            )
            return {"ticker": ticker, "result": result}
        except Exception as e:
            return JSONResponse({"error": str(e)}, status_code=500)

    return app
