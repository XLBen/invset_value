"""导出服务 —— Excel + JSON 输出"""

import json
import math
import os

import numpy as np
import pandas as pd

from src.config import settings
from src.core.models import EXPORT_COL_MAP


def _clean_json(obj):
    if isinstance(obj, dict):
        return {k: _clean_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean_json(v) for v in obj]
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
    if isinstance(obj, (np.floating, np.integer)):
        return obj.item()
    if pd.isna(obj):
        return None
    return obj


def _strip_internal(record: dict) -> dict:
    """剥离管道内部字段（下划线前缀），不进入对外导出。"""
    return {k: v for k, v in record.items() if not k.startswith("_")}


def export(df: pd.DataFrame, moat_results: dict, market: str = "us", market_name: str = "") -> tuple:
    out_dir = os.path.join(settings.OUTPUT_DIR, market)
    os.makedirs(out_dir, exist_ok=True)

    df_out = df.copy()
    df_out["moat_analysis"] = df_out["ticker"].map(moat_results).fillna("")

    excel_path = _export_excel(df_out, out_dir, market)
    json_path = _export_json(df_out, moat_results, out_dir, market, market_name)

    return excel_path, json_path


def _export_excel(df_out: pd.DataFrame, out_dir: str, market: str = "us") -> str:
    excel_path = os.path.join(out_dir, f"错杀股筛选_{market}_{settings.DATE_STR}.xlsx")
    df_renamed = df_out.rename(columns=EXPORT_COL_MAP)
    excel_cols = [v for v in EXPORT_COL_MAP.values() if v in df_renamed.columns]

    with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
        df_renamed[excel_cols].to_excel(writer, sheet_name="错杀股筛选", index=False)
        ws = writer.sheets["错杀股筛选"]
        for col_idx, col_name in enumerate(excel_cols, 1):
            max_len = max(len(str(col_name)), df_renamed[col_name].astype(str).str.len().max() or 10)
            ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = min(max_len + 4, 25)
        if "护城河分析(AI)" in excel_cols:
            idx = excel_cols.index("护城河分析(AI)") + 1
            ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = 60

    print(f"\n📁 Excel: {excel_path}")
    return excel_path


def _export_json(df_out: pd.DataFrame, moat_results: dict, out_dir: str, market: str, market_name: str = "") -> str:
    json_path = os.path.join(out_dir, "data.json")

    upside = df_out.get("upside", pd.Series(dtype=float))
    score = df_out.get("factor_score", df_out.get("mispricing_score", pd.Series(dtype=float)))

    json_data = {
        "date": settings.DATE_STR,
        "market": market,
        "market_name": market_name or market,
        "stats": {
            "total_fetched": int(df_out.attrs.get("total_fetched", len(df_out))),
            "total_screened": int(df_out.attrs.get("total_screened", len(df_out))),
            "total_undervalued": len(df_out),
            "avg_upside": round(float(upside.mean()), 2) if not upside.empty else 0,
            "max_score": round(float(score.max()), 2) if not score.empty else 0,
            "api_key_available": bool(settings.DEEPSEEK_API_KEY),
        },
        "stocks": [_strip_internal(r) for r in df_out.to_dict(orient="records")],
        "moat_results": moat_results,
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(_clean_json(json_data), f, ensure_ascii=False, allow_nan=False)

    print(f"📁 JSON: {json_path}")
    return json_path
