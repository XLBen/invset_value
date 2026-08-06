# 价值投资选股器

全球市场多因子估值筛选 + AI 护城河分析。

## 快速开始

```bash
uv sync                          # 安装依赖（Python ≥ 3.11）
uv run python app.py us          # 筛选美股
uv run python app.py cn          # 筛选 A 股
uv run python app.py us --serve  # 启动 Web 阅读器
```

市场代码：`us` 美股 | `cn` A股 | `uk` 英股 | `jp` 日股 | `kr` 韩股 | `de` 德股 |
`fr` 法股 | `es` 西股 | `it` 意股 | `hk` 港股 | `in` 印度 | `au` 澳洲 |
`ru` 俄罗斯 | `sa` 南美 | `me` 中东 | `no` 北欧 | `se` 东南亚 | `ee` 东欧 |
`af` 非洲 | `ba` 巴尔干 | `ca` 中亚

## 配置

复制 `.env.example` 为 `.env`，填入 DeepSeek API Key 与可选代理。

## 架构

见 `docs/ARCHITECTURE.md`（重构中）。

## 开发

```bash
uv run ruff check src tests
uv run mypy src
uv run pytest
```
