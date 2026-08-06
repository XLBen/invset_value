"""CLI 入口 —— typer 结构化命令

规范用法:
  uv run python -m src.cli run us [--serve] [--clean]
  uv run python -m src.cli serve us
  uv run python -m src.cli clean all

旧式兼容（app.py 转调本模块）:
  python app.py us | python app.py us --serve | python app.py us --clean
"""

import typer

from src.controllers import cli as controllers
from src.controllers import web

app = typer.Typer(help="价值投资选股器", no_args_is_help=True)


@app.command()
def run(
    market: str = typer.Argument("us", help="市场代码（us/cn/...）或 all"),
    serve: bool = typer.Option(False, "--serve", "-s", help="启动 Web 阅读器"),
    clean: bool = typer.Option(False, "--clean", "-c", help="清除指定市场数据"),
):
    """筛选指定市场；market=all 全市场扫描"""
    if clean:
        controllers.clean(market)
    elif serve:
        web.run(market)
    elif market == "all":
        _run_all()
    else:
        controllers.run(market)


@app.command()
def serve(market: str = typer.Argument("us", help="市场代码")):
    """启动 Web 阅读器"""
    web.run(market)


@app.command()
def clean(market: str = typer.Argument("all", help="市场代码或 all")):
    """清除指定市场（或全部）数据"""
    controllers.clean(market)


def _run_all():
    """全球全市场扫描"""
    import traceback

    from src.markets.registry import markets

    codes = list(markets.keys())
    print("=" * 60)
    print(f"  🌍 全球全市场扫描 — {len(codes)} 个市场")
    print("=" * 60)
    print(f"  顺序: {', '.join(codes)}")

    for i, code in enumerate(codes, 1):
        print(f"\n{'='*60}")
        print(f"  [{i}/{len(codes)}] {markets[code].name} ({code})")
        print(f"{'='*60}")
        try:
            controllers.run(code)
        except SystemExit:
            continue
        except Exception as e:
            print(f"  ❌ {code} 失败: {e}")
            traceback.print_exc()
            continue


def dispatch(market: str, serve_flag: bool = False, clean_flag: bool = False):
    """旧式兼容入口：app.py 将裸 market 参数转调到这里。"""
    run(market=market, serve=serve_flag, clean=clean_flag)


if __name__ == "__main__":
    app()
