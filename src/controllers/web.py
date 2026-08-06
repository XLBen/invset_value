"""Web 控制器 —— HTTP 服务 + 前端阅读器"""

import http.server
import json
import os
import sys
import urllib.parse
from src.config import settings
from src.routes.api import handle_data, handle_health, handle_analyze


class ReaderServer(http.server.SimpleHTTPRequestHandler):
    market_code = "us"
    project_root = "."

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/api/data":
            self._json(handle_data(market=self.market_code))
        elif parsed.path == "/api/analyze":
            self._json(handle_analyze(parsed.query, market=self.market_code))
        elif parsed.path == "/api/health":
            self._json(handle_health())
        elif parsed.path in ("/", ""):
            self._serve(os.path.join(self.project_root, "templates", "viewer.html"), "text/html")
        elif parsed.path == "/viewer.html":
            self._serve(os.path.join(self.project_root, "templates", "viewer.html"), "text/html")
        elif parsed.path.startswith("/output/"):
            fp = os.path.join(self.project_root, parsed.path.lstrip("/"))
            if os.path.exists(fp):
                self._serve(fp)
            else:
                self.send_error(404)
        else:
            super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/analyze":
            self._json(handle_analyze(parsed.query, market=self.market_code))
        else:
            self.send_error(404)

    def _json(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"))

    def _serve(self, filepath, mime=None):
        ext_map = {".html": "text/html", ".css": "text/css", ".js": "application/javascript",
                   ".json": "application/json",
                   ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
        ext = os.path.splitext(filepath)[1]
        ct = mime or ext_map.get(ext, "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", f"{ct}; charset=utf-8")
        self.end_headers()
        with open(filepath, "rb") as f:
            self.wfile.write(f.read())

    def log_message(self, format, *args):
        if "/api/" in str(args[0]):
            print(f"  {args[0]}")


def run(market: str = "us"):
    project_root = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..")
    )
    os.chdir(project_root)

    json_path = os.path.join(project_root, settings.OUTPUT_DIR, market, "data.json")
    if not os.path.exists(json_path):
        print(f"\n❌ output/{market}/data.json 不存在，请先运行: python3 app.py {market}")
        sys.exit(1)

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    print("=" * 60)
    print(f"  📈 {data.get('market_name', data.get('market', '?'))}价值投资 · 错杀股阅读器")
    print("=" * 60)
    print(f"\n📊 加载数据: {len(data.get('stocks', []))} 只被低估股票")
    ai_status = "已配置" if settings.DEEPSEEK_API_KEY else "未配置"
    print(f"   AI分析: {ai_status}")

    server = http.server.HTTPServer((settings.SERVER_HOST, settings.SERVER_PORT), ReaderServer)
    ReaderServer.market_code = market
    ReaderServer.project_root = project_root
    url = f"http://localhost:{settings.SERVER_PORT}"
    print(f"\n🚀 阅读器已启动: {url}")
    print(f"   Ctrl+C 退出\n")
    print("-" * 60)

    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        pass

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n\n👋 已关闭")
        server.shutdown()
