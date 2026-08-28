"""筛选管道 — 2026 v2: 两阶段管线（估值初筛 → 多因子精排）

Phase 0: 质量基础过滤（PE/ROE/市值）
Phase 1: Piotroski F-Score 淘汰极端价值陷阱
Phase 2: 行业分类 → 5 框架分配
Phase 3: 行业中位数计算
Phase 4: 五算法估值初筛 → 至少 1 个算法合格才进入下一阶段
Phase 5: 8 因子精排（scoring.compute_factor_scores）
Phase 6: 排序 + 行业集中度封顶
"""

from collections import Counter

import pandas as pd

from src.config import settings
from src.core.industry import (
    FRAMEWORK_FINANCIAL,
    FRAMEWORK_NAMES,
    classify,
    is_financial,
)
from src.core.methods import ALGO_SYMBOL, algo_count, evaluate_all
from src.core.quality import compute_quality
from src.core.scoring import compute_batch
from src.infrastructure.financials import candidate_floor

# ── Phase 0: 质量基础过滤 ─────────────────────────────────────────────────────

def quality_filter(df: pd.DataFrame, floor: float) -> pd.DataFrame:
    mask = (
        df["price"].notna() & (df["price"] > 0)
        & df["market_cap"].notna() & (df["market_cap"] >= floor)
    )
    if "pe" in df.columns:
        earnings_value = (
            df["pe"].notna() & (df["pe"] > 0)
            & (df["eps"].notna() & (df["eps"] > 0) if "eps" in df.columns else True)
        )
        asset_value = (
            df["pb"].notna() & (df["pb"] > 0)
            & (df["bvps"].notna() & (df["bvps"] > 0) if "bvps" in df.columns else True)
        ) if "pb" in df.columns else False
        mask = mask & (earnings_value | asset_value)
    elif "eps" in df.columns:
        mask = mask & (df["eps"].notna() & (df["eps"] > 0))
    if "roe" in df.columns:
        roe_ok = df["roe"].isna() | (df["roe"] >= settings.MIN_ROE * 100)
        mask = mask & roe_ok

    filtered = df[mask].copy()
    dropped = len(df) - len(filtered)
    if dropped > 0:
        print(f"   🧹 质量基础过滤: 淘汰 {dropped} 只（无盈利或资产估值依据/ROE过低/无价格/市值不足）")
    return filtered


# ── Phase 1: Piotroski F-Score 淘汰价值陷阱 ────────────────────────────────────

def _compute_fscore_and_penalties(df: pd.DataFrame, enforce_quality: bool = False) -> pd.DataFrame:
    qualities = df.apply(lambda r: compute_quality(r.to_dict()), axis=1).tolist()
    levels = [q.get("data_level", 1) for q in qualities]

    df = df.copy()
    df["_f_score"] = [q["f_score"] for q in qualities]
    df["_quality_score"] = [q["quality_score"] for q in qualities]
    df["_is_trap"] = [q["is_trap"] for q in qualities]
    df["_is_leverage_roe"] = [q["is_leverage_roe"] for q in qualities]
    df["_safety_issues"] = [q["safety"]["issues"] for q in qualities]
    df["_dupont_em"] = [q["dupont"].get("equity_multiplier") for q in qualities]
    df["_data_level"] = levels

    extreme_traps = df[(df["_data_level"] >= 2) & (df["_f_score"] <= 1)]
    if len(extreme_traps) > 0:
        print(f"   🚫 极端价值陷阱: 淘汰 {len(extreme_traps)} 只(F≤1,Level≥2)")
    df = df[~((df["_data_level"] >= 2) & (df["_f_score"] <= 1))].copy()

    if enforce_quality:
        quality_mask = (
            (df["_data_level"] >= 2)
            & (df["_f_score"] >= settings.MIN_F_SCORE)
        )
        rejected = int((~quality_mask).sum())
        if rejected:
            print(
                f"   🛡️  最终质量门槛: 淘汰 {rejected} 只（财报不完整或 F-Score<{settings.MIN_F_SCORE}）"
            )
        df = df[quality_mask].copy()

    low_q = df[(df["_f_score"] <= 3) & (df["_data_level"] >= 2)]
    if len(low_q) > 0:
        print(f"   ⚠️  低质量候选: {len(low_q)} 只(F≤3)")

    return df


# ── Phase 2: 行业分类 ─────────────────────────────────────────────────────────

def _classify_industries(df: pd.DataFrame) -> pd.DataFrame:
    df["_framework"] = df.apply(lambda r: classify(r.to_dict()), axis=1).tolist()
    return df


# ── Phase 3: 行业中位数 ────────────────────────────────────────────────────────

def _compute_ind_medians(df: pd.DataFrame) -> tuple:
    pe_med = df.dropna(subset=["pe"]).groupby("industry")["pe"].median()
    pb_med = df.dropna(subset=["pb"]).groupby("industry")["pb"].median()
    return pe_med, pb_med


# ── Phase 4: 五算法估值初筛 ────────────────────────────────────────────────────

def screen_one(r: dict, market_code: str, pe_med, pb_med) -> dict | None:
    """对单只股票运行五算法估值。至少 1 个算法合格返回扩充后的记录，否则返回 None。"""
    ind = r.get("industry", "Other")
    fw = r["_framework"]
    is_fin = is_financial(r)

    ind_pe = pe_med.get(ind) if ind in pe_med.index else None
    ind_pb = pb_med.get(ind) if ind in pb_med.index else None

    algos = evaluate_all(r, market_code, ind_pe, ind_pb, fw, is_fin)
    qualifying = [a for a in algos if a.qualifies]
    if not qualifying:
        return None

    out = r.copy()
    for a in algos:
        out[f"fv_{a.key}"] = a.fair_value
        out[f"score_{a.key}"] = a.score
        out[f"penalty_{a.key}"] = a.penalty

    out["qualified"] = "".join(ALGO_SYMBOL[a.key] for a in qualifying)
    fair = sum(a.fair_value for a in qualifying) / len(qualifying)
    out["fair_price"] = round(fair, 2)
    out["upside"] = round((fair - r["price"]) / r["price"] * 100, 1)
    out["n_algos_pass"] = len(qualifying)

    flags = []
    if fw == FRAMEWORK_FINANCIAL:
        flags.append("金融")
    if r.get("_is_leverage_roe"):
        flags.append("杠杆ROE")
    out["_flags"] = ";".join(flags)

    return out


def _valuation_screen(df: pd.DataFrame, market_code: str, pe_med, pb_med) -> list:
    """对每只股票运行五算法估值，至少 1 个算法合格（qualifies=True）才通过初筛"""
    results = df.apply(
        lambda row: screen_one(row.to_dict(), market_code, pe_med, pb_med),
        axis=1,
    ).tolist()
    passed = [r for r in results if r is not None]
    print(f"   🎯 估值初筛: {len(passed)}/{len(df)} 只通过（≥1算法合格）")
    return passed

    print(f"   🎯 估值初筛: {len(passed)}/{len(df)} 只通过（≥1算法合格）")
    return passed


# ── Phase 5: 8 因子精排 ────────────────────────────────────────────────────────

def _factor_ranking(passed: list, pe_med, pb_med) -> list:
    """对通过估值初筛的股票，运行 8 因子精细打分（权重来自 settings）"""
    scored = compute_batch(passed, pe_med, pb_med, weights=settings.FACTOR_WEIGHTS)
    for s in scored:
        s["mispricing_score"] = s["factor_score"]
    scored.sort(
        key=lambda x: (x["factor_score"], x.get("_factor_coverage", 0)),
        reverse=True,
    )
    return scored


# ── Phase 6: 行业集中度封顶 ────────────────────────────────────────────────────

def _apply_industry_caps(results: list, top_n: int) -> list:
    max_fin = max(2, int(top_n * settings.MAX_FINANCIAL_PCT))
    max_ind = max(2, int(top_n * settings.MAX_SINGLE_INDUSTRY_PCT))

    selected = []
    fin_count = 0
    ind_count: dict[str, int] = {}

    for stock in results:
        fw = stock["_framework"]
        ind = stock.get("industry", "Other")

        if fw == FRAMEWORK_FINANCIAL and fin_count >= max_fin:
            continue
        if ind_count.get(ind, 0) >= max_ind:
            continue

        selected.append(stock)
        if fw == FRAMEWORK_FINANCIAL:
            fin_count += 1
        ind_count[ind] = ind_count.get(ind, 0) + 1

        if len(selected) >= top_n:
            break

    return selected


# ── 主管线 ─────────────────────────────────────────────────────────────────────

def run_pipeline(df: pd.DataFrame, market=None, enforce_quality: bool = False) -> tuple:
    if market is None:
        return None, None, None, None

    floor = candidate_floor(market)
    total_in = len(df)

    # Phase 0: 质量基础过滤
    df = quality_filter(df, floor)
    if len(df) == 0:
        print(f"\n❌ 基础过滤后候选为空（市值≥{floor / 1e9:.0f}B 无股票）")
        return None, None, None, None

    # Phase 1: Piotroski F-Score
    df = _compute_fscore_and_penalties(df, enforce_quality=enforce_quality)
    if len(df) == 0:
        print("\n❌ F-Score过滤后无股票")
        return None, None, None, None

    # Phase 2: 行业分类
    df = _classify_industries(df)
    fw_dist = Counter(FRAMEWORK_NAMES.get(f, str(f)) for f in df["_framework"])
    print(f"   🏷️  行业分类: {' | '.join(f'{n}:{c}' for n, c in fw_dist.most_common())}")

    # Phase 3: 行业中位数
    pe_med, pb_med = _compute_ind_medians(df)
    n_algos = algo_count(market.code)
    print(f"     候选池: {len(df)} 只(总{total_in}只) | {n_algos}算法估值初筛")

    # Phase 4: 五算法估值初筛
    passed = _valuation_screen(df, market.code, pe_med, pb_med)
    if not passed:
        print("\n⚠️  无股票通过估值初筛")
        return None, None, None, None

    # Phase 5: 8 因子精排
    scored = _factor_ranking(passed, pe_med, pb_med)
    if enforce_quality:
        before = len(scored)
        scored = [
            s for s in scored
            if s.get("_factor_coverage", 0) >= settings.MIN_FACTOR_COVERAGE
        ]
        if before != len(scored):
            print(
                f"   📚 数据完整度门槛: 淘汰 {before - len(scored)} 只（因子覆盖不足）"
            )
        if not scored:
            print("\n⚠️  没有足够财务数据支持最终评分")
            return None, None, None, None

    # Phase 6: 排序 + 行业上限
    top_n = settings.TOP_N
    capped = _apply_industry_caps(scored, top_n)
    capped_df = pd.DataFrame(capped) if capped else pd.DataFrame(scored[:top_n])

    fw_in_result = Counter(
        FRAMEWORK_NAMES.get(r["_framework"], "?") for _, r in capped_df.iterrows()
    )
    factor_scores = capped_df["factor_score"].tolist()
    print(f"     最终入选: {len(capped_df)}/{len(scored)} 只（因子分中位 {pd.Series(factor_scores).median():.1f}）")
    print(f"     行业分布: {' | '.join(f'{n}:{c}' for n, c in fw_in_result.most_common())}")
    print(f"     行业上限: 金融≤{max(2, int(top_n*settings.MAX_FINANCIAL_PCT))}只 "
          f"单行业≤{max(2, int(top_n*settings.MAX_SINGLE_INDUSTRY_PCT))}只")

    # 构建全量输出 DataFrame
    all_scored_df = pd.DataFrame(scored)
    all_scored_df.attrs["total_fetched"] = total_in
    all_scored_df.attrs["total_screened"] = len(df)

    return capped_df, all_scored_df, None, None


def print_preview(df, moat_results):
    top = min(10, len(df))
    print(f"\n🏆 最佳价值股 Top {top}:")
    print("-" * 130)
    preview_cols = ["ticker", "name", "price", "fair_price", "upside",
                    "factor_score", "pe", "pb", "roe", "qualified"]
    available_cols = [c for c in preview_cols if c in df.columns]

    preview = df.head(top)[available_cols]
    for i, (_, row) in enumerate(preview.iterrows(), 1):
        moat_preview = (moat_results.get(row["ticker"], "") or "")[:50]
        flags = row.get("_flags", "")
        flag_str = f" [{flags}]" if flags else ""
        fs = row.get("factor_score", "N/A")
        print(f" #{i:<2} {row['ticker']:<6s} {str(row['name'])[:22]:<22s} "
              f"${row['price']:<7.2f}→${row['fair_price']:<7.2f} "
              f"↑{row['upside']:<6.1f}% 因子{fs:<5} "
              f"PE{str(row['pe']):<6s} PB{str(row['pb']):<6s} "
              f"ROE{str(row['roe']):<6s}% 入选{row['qualified']}{flag_str}")

        if moat_preview:
            print(f"     🏰 {moat_preview}...")

        if "factor_detail" in row.index:
            fd = row["factor_detail"]
            if isinstance(fd, dict):
                parts = [f"估值{fd.get('valuation',0):.0f}"]
                parts.append(f"质量{fd.get('quality',0):.0f}")
                parts.append(f"FCF{fd.get('fcf',0):.0f}")
                parts.append(f"盈利{fd.get('profitability',0):.0f}")
                print(f"      📊 {' | '.join(parts)}")
    print("-" * 130)
