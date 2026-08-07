"""导出边界测试：内部字段不得泄漏到 data.json"""

import json
import os

import pandas as pd

from src.core.export import _export_json, _strip_internal


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame([{
        "ticker": "T", "name": "X", "pe": 10.0, "factor_score": 60.0,
        "factor_detail": {"valuation": 12.5},
        "_f_score": 7, "_flags": "金融", "_framework": 0,
        "_is_trap": False, "_data_level": 2,
    }])


def test_strip_internal():
    rec = {"ticker": "T", "_f_score": 7, "factor_detail": {"a": 1}}
    out = _strip_internal(rec)
    assert "_f_score" not in out
    assert out["ticker"] == "T"
    assert "factor_detail" in out


def test_export_json_no_internal_fields(tmp_path):
    out_dir = str(tmp_path / "mkt")
    os.makedirs(out_dir, exist_ok=True)
    df = _sample_df()
    df.attrs["total_fetched"] = 100
    df.attrs["total_screened"] = 10

    path = _export_json(df, {"T": "护城河：品牌"}, out_dir, "mkt", "测试市场")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)

    assert data["market"] == "mkt"
    assert len(data["stocks"]) == 1
    rec = data["stocks"][0]
    leaked = [k for k in rec if k.startswith("_")]
    assert not leaked, f"内部字段泄漏: {leaked}"
    assert rec["ticker"] == "T"
    assert rec["factor_detail"] == {"valuation": 12.5}
    assert data["moat_results"]["T"] == "护城河：品牌"
