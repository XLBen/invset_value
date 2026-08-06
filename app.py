#!/usr/bin/env python3
"""价值投资选股器 —— 兼容入口

旧式调用（保持可用）:
  python3 app.py us               筛选美股
  python3 app.py us --serve       启动 Web 阅读器
  python3 app.py us --clean       清除指定市场数据
  python3 app.py all              全市场扫描

规范调用（typer）:
  uv run python -m src.cli run us [--serve] [--clean]
  uv run python -m src.cli --help
"""

import sys

from src.cli import app as typer_app
from src.cli import dispatch

_KNOWN_COMMANDS = {"run", "serve", "clean", "help"}


def main():
    args = sys.argv[1:]
    first = args[0] if args else ""

    # 裸 market 参数（旧式）→ 转调 typer 命令函数
    if first and not first.startswith("-") and first not in _KNOWN_COMMANDS:
        serve_flag = any(a in ("--serve", "-s") for a in args[1:])
        clean_flag = any(a in ("--clean", "-c") for a in args[1:])
        dispatch(first, serve_flag, clean_flag)
        return

    # 其余交给 typer（run/serve/clean/--help）
    typer_app()


if __name__ == "__main__":
    main()
