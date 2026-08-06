"""golden 基准生成器

从 tests/fixtures/*.parquet 读取确定性输入，运行当前管线（v1 行为），
将输出快照写入 tests/golden/<market>.json。

用途：P1 领域层重构后，用同一 fixture 重跑并与此文件逐位比对，
保证"行为不变"。

用法:
    uv run python tests/golden/generate.py
"""

import hashlib
import json
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from src.core.screener import run_pipeline
from src.markets.registry import markets

GOLDEN_DIR = os.path.join(os.path.dirname(__file__))
FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "..", "fixtures")


def _hash_input(df: pd.DataFrame) -> str:
    """输入指纹：行数 + 列集 + 内容哈希（保证 fixture 未被改动）"""
    payload = json.dumps(
        df.sort_index(axis=1).astype(str).to_dict(orient="list"),
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _to_jsonable(df: pd.DataFrame) -> list:
    """DataFrame → JSON 可序列化 records（NaN → None）"""
    import math

    out = []
    for rec in df.to_dict(orient="records"):
        cleaned = {}
        for k, v in rec.items():
            if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
                v = None
            if isinstance(v, dict):
                v = {
                    kk: (None if isinstance(vv, float) and math.isnan(vv) else vv)
                    for kk, vv in v.items()
                }
            cleaned[k] = v
        out.append(cleaned)
    return out


def _norm_market(market_code: str):
    """构造与真实 MarketConfig 等价的对象（run_pipeline 仅用 code/cap_min）"""
    m = markets[market_code]
    return m


def generate(market_code: str) -> None:
    fixture = os.path.join(FIXTURES_DIR, f"{market_code}.parquet")
    if not os.path.exists(fixture):
        print(f"✗ 缺少 fixture: {fixture}")
        return

    df = pd.read_parquet(fixture)
    market = _norm_market(market_code)

    capped_df, all_scored_df, _, _ = run_pipeline(df, market)
    if capped_df is None:
        print(f"✗ {market_code}: 管线无输出")
        return

    snapshot = {
        "market": market_code,
        "input_hash": _hash_input(df),
        "input_rows": len(df),
        "capped": _to_jsonable(capped_df),
        "all_scored": _to_jsonable(all_scored_df) if all_scored_df is not None else [],
    }

    out_path = os.path.join(GOLDEN_DIR, f"{market_code}.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=1, default=str)
    print(
        f"✓ {market_code}: {len(snapshot['capped'])} 入选 / "
        f"{len(snapshot['all_scored'])} 精排 → {out_path}"
    )


if __name__ == "__main__":
    for mc in sys.argv[1:] or ["cn", "uk"]:
        generate(mc)
