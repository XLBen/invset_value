"""MOEX 数据仓库 — 俄罗斯股票"""

import pandas as pd
import requests

from src.config import settings
from src.core.models import make_stock

MOEX_BASE = "https://iss.moex.com/iss"


def fetch_all_stocks(tickers: list | None = None) -> list:
    """从 MOEX ISS API 抓取俄罗斯股票"""
    print("\n🚀 使用 MOEX ISS API 获取俄罗斯股票...")

    try:
        url = f"{MOEX_BASE}/engines/stock/markets/shares/securities.json"
        params = {"iss.meta": "off", "iss.only": "securities",
                  "securities.columns": "SECID,SHORTNAME,PREVPRICE,FACEVALUE,ISSUESIZE"}
        r = requests.get(url, params=params, timeout=20)
        r.raise_for_status()
        data = r.json()
        rows = data.get("securities", {}).get("data", [])
        cols = data.get("securities", {}).get("columns", [])
        df = pd.DataFrame(rows, columns=cols)
        print(f"   ✅ MOEX 返回 {len(df)} 只股票")
    except Exception as e:
        print(f"   ❌ MOEX API 失败: {e}")
        return []

    stocks = []
    for _, row in df.iterrows():
        try:
            secid = row.get("SECID", "")
            name = row.get("SHORTNAME", secid)
            price = float(row.get("PREVPRICE", 0) or 0)
            face_value = float(row.get("FACEVALUE", 0) or 0)
            issue_size = float(row.get("ISSUESIZE", 0) or 0)

            if price <= 0:
                continue

            market_cap = price * issue_size if issue_size > 0 else None
            if market_cap and market_cap < settings.MIN_MARKET_CAP * 0.5:
                continue

            bvps = face_value if face_value > 0 else None
            pb = (price / bvps) if bvps else None

            stocks.append(make_stock(
                ticker=secid, name=name, price=price,
                market_cap=int(market_cap) if market_cap else 1e11,
                eps=0.01,  # MOEX 不提供 EPS
                sector="MOEX",
                industry="Russian Equity",
                pe=None, pb=round(pb, 2) if pb else None,
                bvps=bvps, roe=None, peg=None,
                market="ru",
            ))
        except Exception:
            continue

    print(f"   ✅ 俄股解析完成: {len(stocks)} 只")
    return stocks
