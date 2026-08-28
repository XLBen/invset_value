# 架构

价值投资选股器（v0.2 重构中）。目标是**领域层与 IO 彻底分离**、**行为逐位一致**
（由 golden 回归守护）、**配置单一来源**。

## 分层

```
src/
  domain/        纯逻辑、零 IO、零 print —— 全部可单测
    models.py      Stock pydantic schema（字段唯一来源）+ make_stock/EXPORT_COL_MAP
  data/          数据源端口
    providers.py    MarketDataProvider Protocol + Yahoo/AkshareCn/AkshareHk/Moex 适配器
                    resolve_provider(market) 取代 cli 的 if/elif 市场特判
  core/          v1 遗留核心（重构过渡区，逐步并入 domain/）
    scoring.py     8 因子打分（权重来自 settings.FACTOR_WEIGHTS，可调）
    methods.py     五算法估值（PE/PB/PEG/Graham/EPV）
    quality.py     Piotroski F-Score / DuPont / 财务健康
    industry.py    行业分类 → 估值框架分配
    screener.py    管道编排（纯函数组合，screen_one 单股初筛）
    export.py      导出（data.json 剥离内部 _ 字段）
    moat.py        DeepSeek 护城河分析（带 sqlite 缓存）
  web/            FastAPI 应用（create_app(market)）+ IP 限流
  markets/       市场注册表与 ticker 列表
  infrastructure/ IO 适配：yfinance/akshare/baostock/moex + 缓存/重试/限速/AI缓存
                  backoff.py（指数退避纯函数）
  config/         pydantic-settings 单一配置源（PEP562 模块级访问兼容）
  cli.py          typer 命令（run/serve/clean），app.py 为旧式兼容转调
```

## 关键约定

1. **行为不变铁律**：任何重构必须通过 `tests/test_screener_golden.py`
   （对 `tests/fixtures/*.parquet` 跑管线，与 `tests/golden/*.json` 逐位比对）。
2. **字段唯一来源**：`src/domain/models.py::Stock`。内部字段（`_` 前缀）
   经 `extra="allow"` 透传，导出边界统一剥离（P2 未完成项）。
3. **配置单一来源**：`src/config/settings.py` 为 pydantic-settings，
   全项目 `settings.X` 经模块级 `__getattr__` 委托实例。

## 数据流

```
抓取(fetch) → parquet 缓存 → 管线(候选扫描→财报补填→质量门槛→估值→评分→封顶) → Excel/JSON + AI护城河
```

## 测试

- `tests/golden/`：基准输出；`tests/fixtures/`：录制的外部数据（已入库）
- `tests/golden/generate.py`：重新生成基准（仅当**有意**改变行为时）
- 单元测试：`tests/test_core_units.py`（算法）、`tests/test_models_schema.py`（模型）、
  `tests/test_ai_cache.py`、`tests/test_settings.py`、`tests/test_web.py`

## 路线图

- P0 地基 ✅（uv/ruff/mypy/pytest/golden）
- P1 领域层 ✅（清理 / 单测 / pydantic schema / 权重可配置 / 去 iterrows）
- P2 ✅（AI 缓存 / provider 端口 / 退避下沉 / 导出边界剥离内部字段）
- P3 CLI+配置 ✅（typer / pydantic-settings）
- P4 Web ✅（FastAPI + 目录遍历防护 + AI 限流）
- P5 CI ✅（GitHub Actions）；日志体系（CLI 仍用 print，作为工具 UX）
