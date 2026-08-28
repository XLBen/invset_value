"""golden 回归测试

对 tests/fixtures/<market>.parquet 跑当前管线，输出必须与
tests/golden/<market>.json 完全一致（float 允许 1e-6 容差）。

这是 P1 领域层重构的"行为不变"守门人。
"""

import math

from src.core.screener import run_pipeline
from src.markets.registry import markets


def _clean(value):
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def _same(a, b, tol: float = 1e-6) -> bool:
    a, b = _clean(a), _clean(b)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(a[k], b[k], tol) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y, tol) for x, y in zip(a, b, strict=True))
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=tol, abs_tol=tol)
    return a == b


def _records(df):
    return [dict(r) for _, r in df.iterrows()] if df is not None else []


def test_input_fixture_unchanged(golden, input_df):
    """fixture 与生成 golden 时的输入指纹一致（防止 fixture 被改动导致回归失效）"""
    import hashlib
    import json

    payload = json.dumps(
        input_df.sort_index(axis=1).astype(str).to_dict(orient="list"),
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    assert digest == golden["input_hash"], "fixture 与 golden 输入不一致，需重新生成"


def test_pipeline_matches_golden(golden, input_df, market_code):
    market = markets[market_code]
    capped_df, all_scored_df, _, _ = run_pipeline(input_df, market)

    assert capped_df is not None, "管线无输出"

    capped = _records(capped_df)
    scored = _records(all_scored_df)

    # 入选数量与顺序
    assert [r["ticker"] for r in capped] == [r["ticker"] for r in golden["capped"]]

    # 字段级逐位比对
    for got, exp in zip(capped, golden["capped"], strict=True):
        assert got.keys() == exp.keys(), "入选记录字段不一致"
        for k in exp:
            assert _same(got.get(k), exp[k]), f"capped.{k} 不一致: {got.get(k)!r} != {exp[k]!r}"

    for got, exp in zip(scored, golden["all_scored"], strict=True):
        assert got.keys() == exp.keys(), "精排记录字段不一致"
        for k in exp:
            assert _same(got.get(k), exp[k]), f"all_scored.{k} 不一致: {got.get(k)!r} != {exp[k]!r}"


def test_final_pipeline_rejects_level1_value_trap():
    """宽松初筛可留候选，但最终结果不能让无财报的 F2 标的穿透。"""
    import pandas as pd

    row = {
        "ticker": "TEST", "name": "test", "market": "cn", "sector": "Other",
        "industry": "Other", "price": 5.0, "market_cap": 4e9, "eps": 1.0,
        "avg_eps": 1.0, "pe": 5.0, "pb": 1.0, "bvps": 5.0, "roe": 15.0,
        "earnings_growth": 5.0, "loss_years_5": 0,
    }
    capped, scored, _, _ = run_pipeline(
        pd.DataFrame([row]), markets["cn"], enforce_quality=True
    )
    assert capped is None
    assert scored is None
