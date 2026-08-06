"""通用工具函数"""

import io

import pandas as pd
import requests

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


def fetch_json(url: str, headers: dict | None = None, timeout: int = 15) -> dict:
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    r = requests.get(url, headers=h, timeout=timeout)
    r.raise_for_status()
    return r.json()


def fetch_html_tables(url: str, headers: dict | None = None, timeout: int = 15) -> list:
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    r = requests.get(url, headers=h, timeout=timeout)
    r.raise_for_status()
    return pd.read_html(io.StringIO(r.text))


def is_valid_ticker(sym: str) -> bool:
    if not sym or not sym.isascii():
        return False
    if any(c in sym for c in "^$/:?"):
        return False
    return True
