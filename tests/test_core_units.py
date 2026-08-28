"""核心领域逻辑单元测试

用合成输入 + 手算期望值，精确刻画估值算法/因子打分/质量评分的当前行为。
任何 P1 重构若改变这些数值，即视为破坏"行为不变"铁律。
"""

import pandas as pd
import pytest

from src.core import industry as ind
from src.core import methods as m
from src.core import quality as q
from src.core import scoring as s

# ── industry.classify ────────────────────────────────────────────────────────

class TestClassify:
    def test_financial_by_sector(self):
        row = {"sector": "Financial Services", "industry": "Banks", "pe": 10, "eps": 1.0}
        assert ind.classify(row) == ind.FRAMEWORK_FINANCIAL

    def test_cyclical_by_industry(self):
        row = {"sector": "Other", "industry": "Oil & Gas E&P", "pe": 5, "eps": 2.0}
        assert ind.classify(row) == ind.FRAMEWORK_CYCLICAL

    def test_growth_by_sector(self):
        row = {"sector": "Technology", "industry": "Software", "pe": 20, "eps": 1.0}
        assert ind.classify(row) == ind.FRAMEWORK_GROWTH

    def test_reit(self):
        row = {"sector": "Real Estate", "industry": "REIT", "pe": 15, "eps": 1.0}
        assert ind.classify(row) == ind.FRAMEWORK_REIT

    def test_general_fallback(self):
        row = {"sector": "Consumer Defensive", "industry": "Beverages", "pe": 12, "eps": 1.0}
        assert ind.classify(row) == ind.FRAMEWORK_GENERAL

    def test_special_when_negative_eps(self):
        row = {"sector": "Technology", "industry": "Software", "pe": -5, "eps": -0.5}
        assert ind.classify(row) == ind.FRAMEWORK_SPECIAL

    def test_special_when_no_pe(self):
        row = {"sector": "Technology", "industry": "Software", "pe": None, "eps": 1.0}
        assert ind.classify(row) == ind.FRAMEWORK_SPECIAL


# ── methods 五算法估值 ─────────────────────────────────────────────────────────

_VAL = {
    "price": 8.0, "eps": 1.0, "avg_eps": 1.0, "roe": 12.0, "bvps": 5.0,
    "pb": 1.6, "pe": 8.0, "div_yield": 2.0, "loss_years_5": 0, "market": "us",
    "eps_cagr5": 8.0, "earnings_growth": 5.0, "debt_to_equity": 50.0,
}


class TestValuation:
    def test_evaluate_all_returns_five_in_order(self):
        results = m.evaluate_all(_VAL, "us")
        assert [a.key for a in results] == ["pe", "pb", "peg", "graham", "epv"]

    def test_typical_value_stock(self):
        results = {a.key: a for a in m.evaluate_all(_VAL, "us")}

        # E/P: fair=1/0.09=11.11，price 8 ≤ 8.33 → 合格
        assert results["pe"].qualifies is True
        assert results["pe"].fair_value == pytest.approx(11.11, abs=1e-2)
        assert results["pe"].score == pytest.approx(38.9, abs=1e-1)

        # PB/ROE: 合理PB=(12%/9%)=1.33，PB=1.6 > 1.33×0.7 → 不合格
        assert results["pb"].qualifies is False
        assert results["pb"].fair_value == pytest.approx(6.67, abs=1e-2)

        # PEG: 保守G=min(8,5)×0.7=3.5，PEG=8/5.5=1.45 > 0.75 → 不合格
        assert results["peg"].qualifies is False

        # Graham: fair=1×(8.5+2×3.5)×(4.4/5)=13.64，price 8 ≤ 10.23 → 合格
        assert results["graham"].qualifies is True
        assert results["graham"].fair_value == pytest.approx(13.64, abs=1e-2)
        assert results["graham"].score == pytest.approx(70.5, abs=1e-1)

        # EPV: 8 > 11.11×0.70=7.78 → 不合格
        assert results["epv"].qualifies is False

    def test_financial_stock_pe_penalty(self):
        """金融股 fw=0：PE 算法 penalty=0.5"""
        results = {a.key: a for a in m.evaluate_all(_VAL, "us", fw=0, is_fin=True)}
        assert results["pe"].penalty == 0.5
        assert results["pb"].penalty == -0.5

    def test_loss_years_blocks_pe(self):
        row = dict(_VAL, loss_years_5=2)
        results = {a.key: a for a in m.evaluate_all(row, "us")}
        assert results["pe"].qualifies is False

    def test_cn_yoy_growth_is_discounted(self):
        normal = m._conservative_growth(None, 370.0)
        yoy = m._conservative_growth(None, 370.0, growth_is_yoy=True)
        assert normal == pytest.approx(20.0)
        assert yoy == pytest.approx(5.25)


# ── screener.screen_one 估值初筛 ────────────────────────────────────────────────

class TestScreenOne:
    @staticmethod
    def _empty_medians():
        return pd.Series(dtype=float), pd.Series(dtype=float)

    def test_qualifying_stock_passes(self):
        from src.core.screener import screen_one

        pe_med, pb_med = self._empty_medians()
        row = dict(_VAL, _framework=4)
        out = screen_one(row, "us", pe_med, pb_med)
        assert out is not None
        assert out["qualified"]  # 非空（≥1 算法）
        assert out["fair_price"] == pytest.approx(12.38, abs=1e-2)
        assert out["upside"] == pytest.approx(54.7, abs=1e-1)
        assert out["n_algos_pass"] == 2

    def test_non_qualifying_stock_returns_none(self):
        from src.core.screener import screen_one

        pe_med, pb_med = self._empty_medians()
        row = {"price": 100.0, "eps": 1.0, "avg_eps": 1.0, "roe": 4.0,
               "loss_years_5": 0, "market": "us", "_framework": 4}
        assert screen_one(row, "us", pe_med, pb_med) is None

    def test_financial_flag(self):
        from src.core.screener import screen_one

        pe_med, pb_med = self._empty_medians()
        row = dict(_VAL, _framework=0)
        out = screen_one(row, "us", pe_med, pb_med)
        assert out is not None
        assert "金融" in out["_flags"]


# ── scoring 因子打分 ───────────────────────────────────────────────────────────

class TestScoring:
    def test_valuation_factor(self):
        pe_med = pd.Series({"Banks": 10.0})
        pb_med = pd.Series({"Banks": 2.0})
        row = {"industry": "Banks", "pe": 5.0, "pb": 1.0}
        # PE折扣 0.5×15=7.5，PB折扣 0.5×10=5 → 12.5
        assert s._f_valuation(row, pe_med, pb_med) == pytest.approx(12.5)

    def test_fcf_yield_factor(self):
        row = {"operating_cf": 1e9, "capital_expenditure": -3e8, "market_cap": 10e9}
        # FCF=ocf+capex=7e8，收益率 7% ≥ 7% → 9
        assert s._f_fcf_yield(row) == 9.0

    def test_momentum_factor(self):
        row = {"low_52w": 50.0, "high_52w": 150.0, "price": 100.0}
        # 距低点 +100% → +3；距高点 33% → -1 → 6
        assert s._f_momentum(row) == 6.0

    def test_safety_factor(self):
        row = {"debt_to_equity": 40.0, "current_ratio": 2.5, "div_yield": 3.0}
        # 4 +2 +1 +1 = 8 → 封顶 7
        assert s._f_safety(row) == 7.0

    def test_capital_allocation_factor(self):
        row = {"shares_outstanding": 95.0, "shares_outstanding_prev": 100.0, "div_yield": 3.0}
        # 回购 5% → +2；股息 1<3≤6 → +1 → 3
        assert s._f_capital_allocation(row) == 3.0

    def test_total_score_caps_at_100(self):
        row = {
            "industry": "Banks", "pe": 5.0, "pb": 1.0, "roe": 25.0, "profit_margin": 35.0,
            "operating_cf": 1e9, "capital_expenditure": -5e8, "market_cap": 5e9,
            "net_income": 8e8, "_f_score": 9, "_data_level": 2,
            "eps_cagr5": 8.0, "earnings_growth": 12.0, "revenue_growth": 15.0,
            "low_52w": 50.0, "high_52w": 100.0, "price": 80.0,
            "debt_to_equity": 20.0, "current_ratio": 3.0, "div_yield": 2.0,
            "shares_outstanding": 100.0, "shares_outstanding_prev": 100.0,
        }
        pe_med = pd.Series({"Banks": 10.0})
        pb_med = pd.Series({"Banks": 2.0})
        f = s.compute_factor_scores(row, pe_med, pb_med)
        assert f["total"] <= 100
        assert set(f["factors"].keys()) == {
            "valuation", "quality", "fcf", "profitability",
            "growth", "momentum", "safety", "capital",
        }

    def test_weights_are_live_config(self):
        """非默认权重应实际改变总分（证明权重配置生效而非摆设）"""
        row = {
            "industry": "Banks", "pe": 5.0, "pb": 1.0, "roe": 15.0, "profit_margin": 20.0,
            "operating_cf": 1e9, "capital_expenditure": -5e8, "market_cap": 1e10,
            "net_income": 5e8, "_f_score": 5, "_data_level": 2,
            "eps_cagr5": 5.0, "earnings_growth": 8.0, "revenue_growth": 10.0,
            "low_52w": 50.0, "high_52w": 100.0, "price": 60.0,
            "debt_to_equity": 50.0, "current_ratio": 2.0, "div_yield": 2.0,
            "shares_outstanding": 100.0, "shares_outstanding_prev": 100.0,
        }
        pe_med = pd.Series({"Banks": 10.0})
        pb_med = pd.Series({"Banks": 2.0})

        base = s.compute_factor_scores(row, pe_med, pb_med)
        # 把估值权重从 25 调到 50（翻倍）→ 总分应上升且 = base + valuation原值
        boosted = s.compute_factor_scores(row, pe_med, pb_med, weights={
            "valuation": 50, "quality": 20, "fcf": 15, "profitability": 12,
            "growth": 10, "momentum": 8, "safety": 7, "capital": 3,
        })
        assert boosted["total"] > base["total"]
        assert boosted["factors"]["valuation"] == pytest.approx(base["factors"]["valuation"] * 2)

    def test_default_weights_identity(self):
        """默认权重（= 上限）时，缩放系数为 1，输出与无权重完全一致"""
        row = {"industry": "Banks", "pe": 5.0, "pb": 1.0}
        pe_med = pd.Series({"Banks": 10.0})
        pb_med = pd.Series({"Banks": 2.0})
        a = s.compute_factor_scores(row, pe_med, pb_med)
        b = s.compute_factor_scores(row, pe_med, pb_med, weights=s.DEFAULT_FACTOR_MAX)
        assert a == b

    def test_missing_data_does_not_get_default_factor_points(self):
        row = {"industry": "Banks", "pe": 5.0, "pb": 1.0}
        pe_med = pd.Series({"Banks": 10.0})
        pb_med = pd.Series({"Banks": 2.0})
        result = s.compute_factor_scores(row, pe_med, pb_med)

        assert result["factors"]["fcf"] == 0.0
        assert result["factors"]["growth"] == 0.0
        assert result["factors"]["momentum"] == 0.0
        assert result["factors"]["safety"] == 0.0
        assert result["coverage"] < 0.5


# ── quality 质量评分 ───────────────────────────────────────────────────────────

class TestQuality:
    def test_full_fscore_level2(self):
        row = {
            "roe": 15.0, "eps": 1.0, "operating_cf": 100.0, "net_income": 80.0,
            "roe_prev": 12.0, "debt_to_equity": 50.0, "debt_to_equity_prev": 60.0,
            "current_ratio": 2.0, "current_ratio_prev": 1.5,
            "shares_outstanding": 100.0, "shares_outstanding_prev": 100.0,
            "profit_margin": 20.0, "profit_margin_prev": 18.0,
            "asset_turnover": 0.8, "asset_turnover_prev": 0.7,
            "total_assets": 1000.0, "div_yield": 3.0, "low_52w": 8.0,
            "price": 10.0, "revenue_growth": 5.0,
        }
        res = q.compute_quality(row)
        assert res["data_level"] == 2
        assert res["f_score"] == 9
        assert res["is_trap"] is False
        assert res["is_leverage_roe"] is False

    def test_negative_eps_quality_drops(self):
        row = {"roe": -10.0, "eps": -1.0}
        res = q.compute_quality(row)
        # level-1 行：无财报，_ps_no_new_shares 保守记 1，其余全 0
        assert res["data_level"] == 1
        assert res["f_score"] == 1
        assert res["is_trap"] is True

    def test_data_level_rules(self):
        assert q._data_level({"operating_cf": 1.0}) == 2
        assert q._data_level({"cfo_ni_ratio": 1.0}) == 2
        assert q._data_level({"avg_eps": 1.0, "eps_cagr5": 5.0}) == 2
        assert q._data_level({"roe": 10.0, "eps": 1.0}) == 1

    def test_cfo_ratio_can_complete_quality_signal(self):
        row = {
            "roe": 12.0, "eps": 1.0, "cfo_ni_ratio": 1.2,
            "equity_multiplier": 1.5,
        }
        res = q.compute_quality(row)
        assert res["data_level"] == 2
        assert res["f_score"] >= 3
