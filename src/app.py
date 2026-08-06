"""应用程序引导 —— CLI / Web 双模式入口

用法:
  python3 app.py <市场>              运行筛选（默认 us）
  python3 app.py <市场> --serve      启动 Web 阅读器
  python3 app.py <市场> --clean      清除指定市场数据
  python3 app.py all                 全市场扫描
  python3 app.py all --clean         清除所有市场数据

市场代码: us 美股 | cn A股 | uk 英股 | jp 日股 | kr 韩股 | de 德股 | fr 法股
         es 西股 | it 意股 | hk 港股 | in 印度 | au 澳洲 | ru 俄罗斯
         sa 南美 | me 中东 | no 北欧 | se 东南亚 | ee 东欧 | af 非洲
         ba 巴尔干 | ca 中亚

示例:
  python3 app.py us                  # 筛选美股
  python3 app.py cn --clean          # 清除 A 股旧数据
  python3 app.py cn                  # 筛选 A 股（需 akshare）
  python3 app.py hk --serve          # 启动港股 Web 阅读器
"""

import sys
import traceback

from src.controllers import cli, web


def main():
    args = sys.argv[1:]
    market = "us"
    serve_mode = False
    clean_mode = False

    for a in args:
        if a == "--serve" or a == "-s":
            serve_mode = True
        elif a == "--clean" or a == "-c":
            clean_mode = True
        elif not a.startswith("-"):
            market = a

    if market == "all" and clean_mode:
        cli.clean("all")
    elif clean_mode:
        cli.clean(market)
    elif market == "all":
        _run_all()
    elif serve_mode:
        web.run(market)
    else:
        cli.run(market)


def _run_all():
    """全球全市场扫描"""
    from src.controllers import cli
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
            cli.run(code)
        except SystemExit:
            continue
        except Exception as e:
            print(f"  ❌ {code} 失败: {e}")
            traceback.print_exc()
            continue


if __name__ == "__main__":
    main()
