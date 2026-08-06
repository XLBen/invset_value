"""领域模型 schema 与 make_stock 行为测试"""

import math

import pytest
from pydantic import ValidationError

from src.domain.models import (
    STOCK_FIELDS,
    Stock,
    make_stock,
    validate_record,
)


def test_stock_fields_cover_legacy_schema():
    """STOCK_FIELDS 派生自 pydantic 模型，覆盖 v1 全部字段 + market"""
    legacy = [
        "ticker", "name", "sector", "industry", "price", "market_cap", "pe", "pb",
        "peg", "eps", "bvps", "roe", "div_yield", "revenue_growth",
        "earnings_growth", "debt_to_equity", "current_ratio", "profit_margin",
        "beta", "low_52w", "high_52w", "avg_eps", "eps_cagr5", "loss_years_5",
        "ncaav_ps", "refined_ncv_ps", "fv_pe", "fv_pb", "fv_peg", "fv_graham",
        "fv_epv", "score_pe", "score_pb", "score_peg", "score_graham",
        "score_epv", "qualified", "fair_price", "upside", "factor_score",
        "mispricing_score", "n_algos_pass", "factor_detail", "pe_val", "pb_val",
        "peg_val", "graham_val", "moat_analysis",
    ]
    assert set(legacy) <= set(STOCK_FIELDS)


def test_make_stock_rounds_and_defaults():
    s = make_stock(
        ticker="AAPL", name="Apple", price=10.567, market_cap=1e12, eps=0.99,
        pe=25.567, roe=30.0, div_yield=0.5,
    )
    assert s["price"] == 10.57
    assert s["pe"] == 25.57
    assert s["roe"] == 30.0
    assert s["market"] == "us"
    assert s["ticker"] == "AAPL"
    # 未传字段应为 None 或不存在（旧行为：仅保留传入字段）
    assert "sector" not in s or s.get("sector") is None


def test_make_stock_none_handling():
    s = make_stock("X", "X Co", None, None, None, pe=None)
    assert s["price"] is None
    assert s["eps"] is None


def test_validate_record_preserves_extra():
    rec = {"ticker": "T", "_f_score": 7, "factor_detail": {"a": 1.0}}
    out = validate_record(rec)
    assert out["ticker"] == "T"
    assert out["_f_score"] == 7
    assert out["factor_detail"] == {"a": 1.0}


def test_validate_record_allows_nan():
    rec = {"ticker": "T", "pe": float("nan")}
    out = validate_record(rec)
    assert math.isnan(out["pe"])


def test_validate_record_rejects_bad_type():
    with pytest.raises(ValidationError):
        validate_record({"ticker": 123})


def test_model_dump_roundtrip():
    raw = {"ticker": "T", "name": "N", "pe": 12.5, "roe": 15.0}
    s = Stock.model_validate(raw)
    assert s.model_dump()["pe"] == 12.5
