"""估值服务 —— PE / PB / PEG / Graham 四模型等权估值（各 25%）"""

import numpy as np
import pandas as pd


def industry_medians(df: pd.DataFrame):
    pe = df.dropna(subset=["pe"]).groupby("industry")["pe"].median()
    pb = df.dropna(subset=["pb"]).groupby("industry")["pb"].median()
    roe = df.dropna(subset=["roe"]).groupby("industry")["roe"].median()
    return pe, pb, roe


def fair_value(row, pe_med, pb_med) -> tuple:
    eps = row["eps"]
    bvps = row.get("bvps")
    peg_raw = row.get("peg")
    industry = row["industry"]

    values = []
    detail = {"pe_val": None, "pb_val": None, "peg_val": None, "graham_val": None}

    if row["pe"] and row["pe"] > 0 and industry in pe_med.index:
        ind_pe = pe_med[industry]
        if ind_pe > 0:
            val = ind_pe * eps
            values.append(val)
            detail["pe_val"] = round(val, 2)

    if bvps and bvps > 0 and row.get("pb") and row["pb"] > 0 and industry in pb_med.index:
        ind_pb = pb_med[industry]
        if ind_pb > 0:
            val = ind_pb * bvps
            values.append(val)
            detail["pb_val"] = round(val, 2)

    if peg_raw and peg_raw > 0 and row["pe"] and row["pe"] > 0:
        fair_pe = row["pe"] / peg_raw
        if 5 < fair_pe < 50:
            val = fair_pe * eps
            values.append(val)
            detail["peg_val"] = round(val, 2)

    if bvps and bvps > 0:
        gv = np.sqrt(22.5 * eps * bvps)
        if gv > 0:
            values.append(gv)
            detail["graham_val"] = round(gv, 2)

    if not values:
        return None, None, detail

    fair = np.mean(values)
    upside = (fair - row["price"]) / row["price"] * 100
    return round(fair, 2), round(upside, 2), detail
