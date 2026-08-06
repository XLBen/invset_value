"""Web 控制器 —— 以 uvicorn 启动 FastAPI 阅读器"""

import os
import sys

from src.config import settings
from src.web.main import create_app


def run(market: str = "us"):
    project_root = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..")
    )
    os.chdir(project_root)

    json_path = os.path.join(project_root, settings.OUTPUT_DIR, market, "data.json")
    if not os.path.exists(json_path):
        print(f"\n❌ {settings.OUTPUT_DIR}/{market}/data.json 不存在，请先运行: python app.py {market}")
        sys.exit(1)

    with open(json_path, encoding="utf-8") as f:
        import json
        data = json.load(f)

    print("=" * 60)
    print(f"  📈 {data.get('market_name', data.get('market', '?'))}价值投资 · 错杀股阅读器")
    print("=" * 60)
    print(f"\n📊 加载数据: {len(data.get('stocks', []))} 只被低估股票")
    ai_status = "已配置" if settings.DEEPSEEK_API_KEY else "未配置"
    print(f"   AI分析: {ai_status}")

    import uvicorn

    app = create_app(market=market)
    url = f"http://{settings.SERVER_HOST}:{settings.SERVER_PORT}"
    print(f"\n🚀 阅读器已启动: {url}")
    print("   Ctrl+C 退出\n")
    print("-" * 60)

    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass

    uvicorn.run(app, host=settings.SERVER_HOST, port=settings.SERVER_PORT, log_level="warning")
