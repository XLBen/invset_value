# 架构

价值投资选股器（v0.2 重构中）。目标是**领域层与 IO 彻底分离**、**行为逐位一致**
（由 golden 回归守护）、**配置单一来源**。

## 分层

```
src/
  domain/        纯逻辑、零 IO、零 print —— 全部可单测
    models.py      Stock pydantic schema（字段唯一来源）+ make_stock/EXPORT_COL_MAP
  core/          v1 遗留核心（重构过渡区，逐步并入 domain/）
    scoring.py     8 因子打分（权重来自 settings.FACTOR_WEIGHTS，可调）
    methods.py     五算法估值（PE/PB/PEG/Graham/EPV）
    quality.py     Piotroski F-Score / DuPont / 财务健康
    industry.py    行业分类 → 估值框架分配
    screener.py    管道编排（纯函数组合）
    moat.py        DeepSeek 护城河分析（客户端，结果缓存见 P2）
  markets/       市场注册表与 ticker 列表
  infrastructure/ IO 适配：yfinance/akshare/baostock/moex + 缓存/重试/限速
  config/        配置（v1 常量模块，P3 迁 pydantic-settings）
  controllers/   CLI / Web 入口
  routes/        旧 Web API（P4 迁 FastAPI）
```

## 关键约定

1. **行为不变铁律**：任何重构必须通过 `tests/test_screener_golden.py`
   （对 `tests/fixtures/*.parquet` 跑管线，与 `tests/golden/*.json` 逐位比对）。
2. **字段唯一来源**：`src/domain/models.py::Stock`。内部字段（`_` 前缀）
   经 `extra="allow"` 透传，导出边界统一剥离（P2）。
3. **评分权重可配置**：`settings.FACTOR_WEIGHTS`，默认 = 各因子上限
   （`src/core/scoring.py::DEFAULT_FACTOR_MAX`），调权重不影响其余行为。

## 数据流

```
抓取(fetch) → parquet 缓存 → 管线(筛选→估值→评分→封顶) → Excel/JSON + AI护城河
```

## 测试

- `tests/golden/`：基准输出；`tests/fixtures/`：录制的外部数据（gitignore）
- `tests/golden/generate.py`：重新生成基准（仅当**有意**改变行为时）
- 单元测试：`tests/test_core_units.py`（算法）、`tests/test_models_schema.py`（模型）

## 路线图

- P0 地基 ✅（uv/ruff/mypy/pytest/golden）
- P1 领域层（清理 ✅ / 单测 ✅ / pydantic schema ✅ / 权重可配置 ✅）
- P2 数据适配层（provider 端口、重试下沉、AI 缓存）
- P3 CLI + pydantic-settings
- P4 Web（FastAPI + 安全修复）
- P5 日志 / CI / 收尾
