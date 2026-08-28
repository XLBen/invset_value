# 价值投资选股器

全球市场多因子估值筛选 + AI 护城河分析。

## 快速开始

```bash
uv sync                          # 安装依赖（Python ≥ 3.11）
uv run python app.py us          # 筛选美股（旧式，等价: uv run python -m src.cli run us）
uv run python app.py cn          # 筛选 A 股
uv run python app.py us --serve  # 启动 Web 阅读器
```

市场代码：`us` 美股 | `cn` A股 | `uk` 英股 | `jp` 日股 | `kr` 韩股 | `de` 德股 |
`fr` 法股 | `es` 西股 | `it` 意股 | `hk` 港股 | `in` 印度 | `au` 澳洲 |
`ru` 俄罗斯 | `sa` 南美 | `me` 中东 | `no` 北欧 | `se` 东南亚 | `ee` 东欧 |
`af` 非洲 | `ba` 巴尔干 | `ca` 中亚

## CLI（typer）

```bash
uv run python -m src.cli run us [--serve] [--clean]   # 筛选
uv run python -m src.cli serve cn                     # Web 阅读器
uv run python -m src.cli clean all                    # 清除数据
uv run python -m src.cli --help
```

## 配置

复制 `.env.example` 为 `.env`，填入 DeepSeek API Key 与可选代理。
所有运行参数集中在 `src/config/settings.py`（pydantic-settings），
环境变量同名覆盖，如 `MAX_WORKERS_YAHOO=5`。

## 数据流

```
抓取(yfinance/akshare/baostock/moex) → parquet 缓存
→ 管线(宽松候选扫描 → 财报补填 → F-Score/数据完整度门槛 → 五算法估值 → 8因子精排 → 行业封顶)
→ Excel/JSON 导出 + DeepSeek 护城河（sqlite 缓存，当日复用）
→ Web 阅读器（FastAPI，防目录遍历 + AI 限流）
```

## 开发

```bash
uv run ruff check src tests
uv run mypy src
uv run pytest          # 含 golden 回归（行为不变守门人）
```

架构与重构路线见 `docs/ARCHITECTURE.md`。
