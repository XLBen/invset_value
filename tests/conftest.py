"""pytest 共享 fixture：加载确定性输入与 golden 基准"""

import json
import os

import pandas as pd
import pytest

TESTS_DIR = os.path.dirname(__file__)
FIXTURES_DIR = os.path.join(TESTS_DIR, "fixtures")
GOLDEN_DIR = os.path.join(TESTS_DIR, "golden")

MARKETS = ["cn", "uk"]


@pytest.fixture(params=MARKETS)
def market_code(request):
    return request.param


@pytest.fixture
def input_df(market_code):
    fp = os.path.join(FIXTURES_DIR, f"{market_code}.parquet")
    return pd.read_parquet(fp)


@pytest.fixture
def golden(market_code):
    fp = os.path.join(GOLDEN_DIR, f"{market_code}.json")
    with open(fp, encoding="utf-8") as f:
        return json.load(f)
