"""财报数据获取 —— 非cn用 yfinance 标准财报；cn 用 baostock 轻量补基础面

派生字段约定（写入 stock dict）：
  avg_eps      EPS（近3年均值，cn 用 trailing epsTTM 近似）
  eps_cagr5    5年EPS复合增速（百分数；cn 无历史数据 → None）
  loss_years_5 亏损年数（cn 无法验证 → 0）
  ncaav_ps     每股净流动资产 (流动资产-总负债)/股本（仅非cn）
  roe          净资产收益率（百分数）
  earnings_growth 盈利增速（cn 用 baostock YOYEPSBasic 近似）
  bvps / pb    每股净资产 / 市净率（cn 用短区间 k-data 补填）

cn 数据策略（稳定性优先）：
  - 5 年 k-data 查询对 baostock 过重（实测 9.4s/只，负载下 20s 超时→看起来卡死），弃用
   - 改为 3 个轻量查询：短区间 k-data(取 PB) + profit_data(ROE/epsTTM) + growth_data(YOYEPS)
  - 每个查询约 0.3-1s，看门狗 10s，全程时间预算上限保证运行必完成
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

from src.config import settings


def _progress(done: int, total: int, label: str, fails: dict | None = None, elapsed: float | None = None):
    """统一行内进度条: 📊 补填财报 [████░░] 123/200 (62%) 失败:2(无数据:1,超时:1) 已用 1m02s"""
    pct = done * 100 // total if total else 100
    width = 16
    filled = width * done // total if total else width
    bar = "█" * filled + "░" * (width - filled)
    suffix = ""
    if fails:
        parts = " ".join(f"{k}×{v}" for k, v in sorted(fails.items(), key=lambda x: -x[1]))
        suffix = f" 失败:{sum(fails.values())}({parts})"
    if elapsed is not None:
        suffix += f" 已用 {elapsed / 60:.0f}m{elapsed % 60:.0f}s"
    print(f"\r  {label} [{bar}] {done}/{total} ({pct}%){suffix}  ", end="", flush=True)


class _SafeLimiter:
    """线程安全限速器包装（供 yfinance 三表并行时共享）"""

    def __init__(self, inner):
        self._inner = inner
        self._lock = threading.Lock()

    def acquire(self):
        with self._lock:
            self._inner.acquire()


def candidate_floor(market) -> float:
    """候选市值下限 = cap_min × 系数（cn 用 0.4 收紧控时，其余 0.2）"""
    ratio = settings.CANDIDATE_CAP_FLOOR.get(market.code, settings.CANDIDATE_CAP_FLOOR["default"])
    return market.cap_min * ratio


# ── yfinance 派生 ──────────────────────────────────────────────────────────

def _num(series, key):
    """从最新一期财报 Series 取数值字段，缺失返回 None"""
    try:
        v = series.get(key)
    except Exception:
        return None
    try:
        if v is None:
            return None
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def fetch_yf_financials(stock, info, limiter=None) -> dict:
    """抓取并派生一只股票的财报字段（income + balance + cash flow），三表并行抓取，任一步骤失败则优雅降级"""
    fin: dict = {}

    inc = bal = cf = None

    def _guarded(method):
        if safe:
            safe.acquire()
        return method()

    safe = _SafeLimiter(limiter) if limiter else None
    try:
        with ThreadPoolExecutor(max_workers=3) as ex:
            f_inc = ex.submit(_guarded, lambda: stock.get_income_stmt(freq="yearly"))
            f_bal = ex.submit(_guarded, lambda: stock.get_balance_sheet(freq="yearly"))
            f_cf = ex.submit(_guarded, lambda: stock.get_cashflow(freq="yearly"))
            try:
                inc = f_inc.result()
            except Exception:
                inc = None
            try:
                bal = f_bal.result()
            except Exception:
                bal = None
            try:
                cf = f_cf.result()
            except Exception:
                cf = None
    except Exception:
        pass

    if inc is not None:
        try:
            eps_vals = []
            for key in ("BasicEPS", "DilutedEPS"):
                if key in inc.index:
                    series = inc.loc[key]
                    vals = []
                    for v in series.dropna().tolist():
                        try:
                            vals.append(float(v))
                        except (TypeError, ValueError):
                            continue
                    if vals:
                        eps_vals = vals
                        break
            if eps_vals:
                recent = eps_vals[:5]          # 最近在前
                avg3 = sum(recent[:3]) / len(recent[:3]) if recent else None
                fin["avg_eps"] = round(avg3, 2) if avg3 is not None else None
                if len(recent) >= 2:
                    oldest, newest = recent[-1], recent[0]
                    if oldest and oldest > 0:
                        cagr = (newest / oldest) ** (1 / (len(recent) - 1)) - 1
                        fin["eps_cagr5"] = round(cagr * 100, 2)
                fin["loss_years_5"] = sum(1 for v in recent if v <= 0)
        except Exception:
            pass

    if bal is not None:
        try:
            shares = info.get("sharesOutstanding") or info.get("impliedSharesOutstanding")
            latest = bal.iloc[:, 0]
            cur_assets = _num(latest, "CurrentAssets")
            total_liab = _num(latest, "TotalLiabilitiesNetMinorityInterest")
            if shares and cur_assets is not None and total_liab is not None:
                fin["ncaav_ps"] = round((cur_assets - total_liab) / shares, 2)
                cash = _num(latest, "CashCashEquivalentsAndShortTermInvestments")
                recv = _num(latest, "Receivables")
                inv = _num(latest, "Inventory")
                refined = (cash or 0) + 0.75 * (recv or 0) + 0.5 * (inv or 0) - total_liab
                fin["refined_ncv_ps"] = round(refined / shares, 2)
        except Exception:
            pass

    if cf is not None:
        try:
            latest_cf = cf.iloc[:, 0]
            prev_cf = cf.iloc[:, 1] if cf.shape[1] > 1 else None
            ocf = _num(latest_cf, "OperatingCashFlow")
            if ocf is not None:
                fin["operating_cf"] = ocf
            if prev_cf is not None:
                ocf_prev = _num(prev_cf, "OperatingCashFlow")
                if ocf_prev is not None:
                    fin["operating_cf_prev"] = ocf_prev
            # net income from cash flow (for F-Score comparison)
            ni_cf = _num(latest_cf, "NetIncome")
            if ni_cf is not None:
                fin["net_income"] = ni_cf
        except Exception:
            pass

    # ── 派生: F-Score quality fields ──
    if inc is not None and inc.shape[1] > 1:
        try:
            cur, prev = inc.iloc[:, 0], inc.iloc[:, 1]
            ni_cur = _num(cur, "NetIncome")
            ni_prev = _num(prev, "NetIncome")
            if ni_cur is not None:
                fin["net_income"] = fin.get("net_income") or ni_cur
            if ni_cur is not None and ni_prev is not None and ni_prev > 0:
                fin["roe_prev"] = round(ni_prev / ni_cur * (fin.get("roe", 15) or 15), 2)
            pm_cur = _num(cur, "GrossProfit")
            rev_cur = _num(cur, "TotalRevenue")
            pm_prev = _num(prev, "GrossProfit")
            rev_prev = _num(prev, "TotalRevenue")
            if pm_cur and rev_cur and rev_cur > 0:
                fin["profit_margin"] = round(pm_cur / rev_cur * 100, 2)
            if pm_prev and rev_prev and rev_prev > 0:
                fin["profit_margin_prev"] = round(pm_prev / rev_prev * 100, 2)
        except Exception:
            pass

    if bal is not None and bal.shape[1] > 1:
        try:
            cur_b, prev_b = bal.iloc[:, 0], bal.iloc[:, 1]
            ta = _num(cur_b, "TotalAssets")
            if ta:
                fin["total_assets"] = ta
                rev = _num(inc.iloc[:, 0], "TotalRevenue") if inc is not None else None
                if rev:
                    fin["asset_turnover"] = round(rev / ta, 2)
            dte = _num(cur_b, "TotalLiabilitiesNetMinorityInterest")
            eq = _num(cur_b, "StockholdersEquity") or _num(cur_b, "TotalEquityGrossMinorityInterest")
            if dte and eq and eq > 0:
                fin["debt_to_equity"] = round(dte / eq * 100, 2)
                fin["equity_multiplier"] = round(1 + dte / eq, 2)
            # prev year
            dte_prev = _num(prev_b, "TotalLiabilitiesNetMinorityInterest")
            eq_prev = _num(prev_b, "StockholdersEquity") or _num(prev_b, "TotalEquityGrossMinorityInterest")
            if dte_prev and eq_prev and eq_prev > 0:
                fin["debt_to_equity_prev"] = round(dte_prev / eq_prev * 100, 2)
            cr = _num(cur_b, "CurrentAssets")
            cl = _num(cur_b, "CurrentLiabilities")
            if cr and cl and cl > 0:
                fin["current_ratio"] = round(cr / cl, 2)
            cr_prev = _num(prev_b, "CurrentAssets")
            cl_prev = _num(prev_b, "CurrentLiabilities")
            if cr_prev and cl_prev and cl_prev > 0:
                fin["current_ratio_prev"] = round(cr_prev / cl_prev, 2)
            shares = info.get("sharesOutstanding")
            shares_prev = info.get("sharesOutstanding")  # approximation
            if shares:
                fin["shares_outstanding"] = shares
                fin["shares_outstanding_prev"] = shares_prev
        except Exception:
            pass

    return fin


# ── baostock（cn） ─────────────────────────────────────────────────────────

def _to_baostock_code(code6: str) -> str:
    if code6[0] == "6":
        return "sh." + code6
    if code6[0] in ("0", "3"):
        return "sz." + code6
    return "bj." + code6


def _f(v):
    try:
        if v is None or str(v).strip() == "":
            return None
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def _bs_query_with_timeout(bs, query, args, kwargs, timeout=10):
    """baostock 阻塞式查询包超时看门狗：超时重置连接并返回 None"""
    box = {}

    def work():
        try:
            box["rs"] = query(*args, **kwargs)
        except Exception as e:
            box["err"] = e

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        # 连接可能卡死 → 重置连接，避免后续查询级联挂起
        try:
            bs.logout()
        except Exception:
            pass
        try:
            bs.login()
        except Exception:
            pass
        return None
    return box.get("rs")


def _bs_collect(rs):
    if rs is None or rs.error_code != "0":
        return []
    rows = []
    try:
        while rs.next():
            rows.append(rs.get_row_data())
    except Exception:
        pass
    return rows


def _bs_pb(bs, bscode) -> float | None:
    """短区间 k-data 取最新市净率 pbMRQ（轻量，避免 5 年重查询）"""
    end = date.today().strftime("%Y-%m-%d")
    start = (date.today() - timedelta(days=15)).strftime("%Y-%m-%d")
    rs = _bs_query_with_timeout(
        bs, bs.query_history_k_data_plus,
        (bscode, "date,close,pbMRQ", start, end, "d", "3"),
        {},
    )
    rows = _bs_collect(rs)
    if not rows:
        return None
    pb = _f(rows[-1][2]) if len(rows[-1]) > 2 else None
    return pb if pb and pb > 0 else None


def _bs_profit(bs, bscode) -> tuple:
    """最新季度 profit_data：返回 (roeAvg小数, epsTTM)，缺返回 (None, None)"""
    for y, q in [(date.today().year - 1, 4), (date.today().year, 1)]:
        rs = _bs_query_with_timeout(bs, bs.query_profit_data, (bscode, y, q), {})
        for row in _bs_collect(rs):
            d = dict(zip(rs.fields, row))
            return _f(d.get("roeAvg")), _f(d.get("epsTTM"))
    return None, None


def _bs_growth(bs, bscode) -> float | None:
    """最新季度 YOYEPSBasic（同比EPS增速，小数），用作 cn 盈利增速近似"""
    for y, q in [(date.today().year - 1, 4), (date.today().year, 1)]:
        rs = _bs_query_with_timeout(bs, bs.query_growth_data, (bscode, y, q), {})
        for row in _bs_collect(rs):
            d = dict(zip(rs.fields, row))
            return _f(d.get("YOYEPSBasic"))
    return None


def _bs_dividend(bs, bscode, price) -> float | None:
    """查询 baostock 最近一次分红，返回股息率(%)，查不到返回 None"""
    for year in range(date.today().year, date.today().year - 3, -1):
        rs = _bs_query_with_timeout(bs, bs.query_dividend_data, (bscode, year, 0), {})
        for row in _bs_collect(rs):
            d = dict(zip(rs.fields, row))
            dps = _f(d.get("dividendCashPsBeforeTax"))
            if dps and price and price > 0:
                return round(dps / price * 100, 2)
    return None


def _bs_balance(bs, bscode) -> dict:
    """查询 baostock 财务指标（资产负债表派生，当年+去年）用于 F-Score/DuPont"""
    out = {}
    for year in [date.today().year - 1, date.today().year - 2]:
        for q in [4, 3, 2, 1]:
            rs = _bs_query_with_timeout(bs, bs.query_balance_data, (bscode, year, q), {})
            rows = _bs_collect(rs)
            if not rows:
                continue
            d = dict(zip(rs.fields, rows[0]))
            label = "prev" if year == date.today().year - 1 else "prev2"
            cr = _f(d.get("currentRatio"))
            ate = _f(d.get("assetToEquity"))
            lta = _f(d.get("liabilityToAsset"))
            if cr is not None:
                out[f"current_ratio_{label}"] = cr
            if ate is not None and ate > 0:
                out[f"equity_multiplier_{label}"] = ate
            if lta is not None and lta > 0:
                out[f"liab_to_asset_{label}"] = lta
            break
    return out


def _bs_cashflow(bs, bscode) -> dict:
    """查询 baostock 现金流质量指标（当年+去年）用于 F-Score/盈利质量"""
    out = {}
    for year in [date.today().year - 1, date.today().year - 2]:
        for q in [4, 3, 2, 1]:
            rs = _bs_query_with_timeout(bs, bs.query_cash_flow_data, (bscode, year, q), {})
            rows = _bs_collect(rs)
            if not rows:
                continue
            d = dict(zip(rs.fields, rows[0]))
            label = "prev" if year == date.today().year - 1 else "prev2"
            cfo_np = _f(d.get("CFOToNP"))
            cfo_or = _f(d.get("CFOToOR"))
            if cfo_np is not None:
                out[f"cfo_ni_{label}"] = cfo_np
            if cfo_or is not None:
                out[f"cfo_or_{label}"] = cfo_or
            break
    return out


def _bs_enrich_deep(bs, s) -> bool:
    """深度补填：财务指标（流动比率/权益乘数/杠杆/CFO质量）用于 F-Score/DuPont。成功一项即 True。"""
    got = False
    bscode = _to_baostock_code(s["ticker"])

    bal = _bs_balance(bs, bscode)
    if bal:
        got = True
        # 当期流动比率/权益乘数 → 供 F-Score/DuPont
        cr = bal.get("current_ratio_prev")
        if cr is not None:
            s["current_ratio"] = cr
        cr2 = bal.get("current_ratio_prev2")
        if cr2 is not None:
            s["current_ratio_prev"] = cr2
        em = bal.get("equity_multiplier_prev")
        if em is not None:
            s["equity_multiplier"] = em
            s["_dupont_em"] = em
        em2 = bal.get("equity_multiplier_prev2")
        if em2 is not None:
            s["equity_multiplier_prev"] = em2
        # 负债率 → D/E
        lta = bal.get("liab_to_asset_prev")
        if lta is not None:
            s["debt_to_equity"] = round(lta / max(1e-6, 1 - lta) * 100, 2)

    cf = _bs_cashflow(bs, bscode)
    if cf:
        got = True
        cfo_ni = cf.get("cfo_ni_prev")
        if cfo_ni is not None:
            s["cfo_ni_ratio"] = round(cfo_ni, 2)
        cfo_ni2 = cf.get("cfo_ni_prev2")
        if cfo_ni2 is not None:
            s["cfo_ni_ratio_prev"] = round(cfo_ni2, 2)

    return got


def _bs_enrich_one(bs, s) -> bool:
    """补填单只 cn 股票（4 个轻量查询）：pb/bvps + roe/avg_eps + earnings_growth + div_yield。成功一项即 True"""
    got = False
    bscode = _to_baostock_code(s["ticker"])
    price = s.get("price")

    pb = s.get("pb") if s.get("pb") and s["pb"] > 0 else _bs_pb(bs, bscode)
    if pb is not None:
        s["pb"] = round(pb, 2)
        if price:
            s["bvps"] = round(price / pb, 2)
        got = True

    roe, eps_ttm = _bs_profit(bs, bscode)
    if roe is not None:
        s["roe"] = round(roe * 100, 2)
        got = True
    if eps_ttm is not None:
        s["avg_eps"] = round(eps_ttm, 2)
        got = True

    yoy = _bs_growth(bs, bscode)
    if yoy is not None:
        s["earnings_growth"] = round(yoy * 100, 2)
        # baostock 的 YOYEPSBasic 是单季度同比，不是长期 CAGR。
        s["_growth_is_yoy"] = True
        got = True

    s["loss_years_5"] = 0   # cn 无历史财报 → 无法验证亏损年数
    return got


def _bs_targets(market, stocks) -> list:
    """候选筛选：市值≥下限，且 PE/PB 已有正值的先验过滤（baostock 只补有效候选）"""
    floor = candidate_floor(market)
    targets = []
    for s in stocks:
        if not (s.get("market_cap") and s["market_cap"] >= floor):
            continue
        pe = s.get("pe")
        pb = s.get("pb")
        asset_value = pb is not None and pb > 0
        if not asset_value and (pe is None or pe <= 0):
            continue
        if not asset_value and pe > settings.MAX_PE:
            continue
        if pb is not None and pb <= 0 and not (pe is not None and pe > 0):
            continue
        targets.append(s)
    return targets


def _bs_login() -> Any:
    """登录 baostock，失败返回 None"""
    try:
        import baostock as bs
        lg = bs.login()
        if lg.error_code != "0":
            print(f"   ⚠️  baostock 登录失败: {lg.error_msg}")
            return None
        return bs
    except Exception as e:
        print(f"   ⚠️  baostock 不可用: {e}")
        return None


def fetch_financials_bs_phase1(market, stocks) -> None:
    """cn：baostock 串行轻量补基础面 Phase 1（PB/ROE/EPS/股息，仅此）。逐只优雅降级+看门狗重置+全局时间预算。"""
    targets = _bs_targets(market, stocks)
    if not targets:
        print(f"   ⚠️  baostock: 无候选股票（市值≥{candidate_floor(market) / 1e10:.1f}千亿），跳过")
        return

    floor = candidate_floor(market)
    print(f"   🏦 baostock 补基础面(Phase1): {len(targets)} 只候选（市值≥{floor / 1e10:.1f}千亿，"
          f"基础查询，预算 {settings.BS_TIME_BUDGET}s）", flush=True)
    bs = _bs_login()
    if bs is None:
        return

    done = 0
    fails: dict[str, int] = {}
    t0 = time.monotonic()
    budget_exhausted = False
    try:
        for i, s in enumerate(targets, 1):
            if time.monotonic() - t0 >= settings.BS_TIME_BUDGET:
                budget_exhausted = True
                print(f"\n   ⏱ 时间预算 {settings.BS_TIME_BUDGET}s 到点，剩余 {len(targets) - i + 1} 只跳过（继续本次运行）", flush=True)
                break
            got = _bs_enrich_one(bs, s)
            if got:
                done += 1
            else:
                fails["无数据"] = fails.get("无数据", 0) + 1
            _progress(i, len(targets), "baostock 基础补填", fails, time.monotonic() - t0)
    finally:
        print("", flush=True)
        try:
            bs.logout()
        except Exception:
            pass

    skipped = len(targets) - done
    if skipped or budget_exhausted:
        print(f"   ⚠️  baostock 基础补填完成: {done}/{len(targets)}（{skipped} 只未补）")
    else:
        print(f"   ✅ baostock 基础补填完成: {done}/{len(targets)}")


def fetch_financials_bs_phase2(market, stocks, passing_tickers: set) -> None:
    """cn：baostock 深度补填 Phase 2（资产负债表+现金流，仅对通过估值初筛的股票）。"""
    targets = [s for s in stocks if s.get("ticker") in passing_tickers]
    if not targets:
        print("   ℹ️  baostock 深度补填: 无入围股票，跳过")
        return

    print(f"   🏦 baostock 深度补填(Phase2): {len(targets)} 只入围（资产负债表+现金流 → F-Score）", flush=True)
    bs = _bs_login()
    if bs is None:
        return

    done = 0
    fails: dict[str, int] = {}
    t0 = time.monotonic()
    budget_exhausted = False
    try:
        for i, s in enumerate(targets, 1):
            if time.monotonic() - t0 >= settings.BS_TIME_BUDGET:
                budget_exhausted = True
                print(
                    f"\n   ⏱ 深度补填达到 {settings.BS_TIME_BUDGET}s 预算，"
                    f"剩余 {len(targets) - i + 1} 只保留待下次补填",
                    flush=True,
                )
                break
            got = _bs_enrich_deep(bs, s)
            if got:
                done += 1
            else:
                fails["无数据"] = fails.get("无数据", 0) + 1
            _progress(i, len(targets), "baostock 深度补填", fails, time.monotonic() - t0)
    finally:
        print("", flush=True)
        try:
            bs.logout()
        except Exception:
            pass

    if budget_exhausted:
        print(f"   ⚠️  baostock 深度补填完成: {done}/{len(targets)}（达到时间预算）")
    else:
        print(f"   ✅ baostock 深度补填完成: {done}/{len(targets)}")
