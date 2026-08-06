"""FastAPI Web 应用测试：安全项（目录遍历/限流）与基本路由"""

import os

import pytest
from fastapi.testclient import TestClient

from src.web.main import create_app


@pytest.fixture
def client():
    app = create_app(market="cn")
    with TestClient(app) as c:
        yield c


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_index_serves_viewer(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "价值投资" in r.text


def test_data_loads_from_output(client):
    # output/cn/data.json 存在则返回 stocks 数组；不存在返回 error（都不该 500）
    r = client.get("/api/data")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, dict)


def test_path_traversal_blocked(client):
    """核心安全项：/output/../.env 不得被访问"""
    r = client.get("/output/../.env")
    assert r.status_code in (404,)
    assert ".env" not in r.text

    r2 = client.get("/output/..%2F.env")
    assert r2.status_code in (404,)


def test_output_serves_existing_file(client):
    """output 目录下真实存在的文件应能访问"""
    data_fp = os.path.join("output", "cn", "data.json")
    if os.path.exists(data_fp):
        r = client.get("/output/cn/data.json")
        assert r.status_code == 200
        assert r.json()["market"] == "cn"


def test_analyze_requires_ticker(client):
    r = client.get("/api/analyze")
    body = r.json()
    assert "error" in body


def test_rate_limit_blocks_rapid_analyze(client):
    """连续快速调用 /api/analyze 应触发限流（429）而非每次都打 LLM"""
    seen_429 = False
    for _ in range(15):
        r = client.get("/api/analyze?ticker=AAPL")
        if r.status_code == 429:
            seen_429 = True
            break
    assert seen_429, "快速调用应被限流拦截"
