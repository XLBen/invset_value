"""配置模块测试：pydantic-settings 加载 + 模块级访问兼容"""

import os

import pytest

from src.config import settings


def test_derived_paths_attached():
    assert settings.OUTPUT_DIR.endswith("output")
    assert settings.CACHE_DIR.endswith(os.path.join("output", "cache"))
    assert settings.DATE_STR  # 非空


def test_tuning_defaults_present():
    assert settings.FACTOR_WEIGHTS["valuation"] == 25
    assert settings.MIN_ROE == 0.05
    assert settings.MAX_PE == 50
    assert settings.TOP_N == 10
    assert settings.CANDIDATE_CAP_FLOOR["cn"] == 0.15


def test_env_override_shape():
    """DEEPSEEK_API_KEY 存在（.env 中配置）或为空字符串，均不抛异常"""
    assert isinstance(settings.DEEPSEEK_API_KEY, str)


def test_missing_attribute_raises():
    with pytest.raises(AttributeError):
        settings.THIS_DOES_NOT_EXIST  # noqa: B018
