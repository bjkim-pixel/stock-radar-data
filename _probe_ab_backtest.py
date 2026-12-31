# -*- coding: utf-8 -*-
"""읽기 전용 백테스트(2026-12-31): 셋업 A(1차 기준봉)·B(2차 재점화) 전 종목 백테스트.

- DB(stock-radar) 읽기 전용. daily_price / daily_metrics / daily_flow / stocks.
- 신호일 종가 판정 → 다음 거래일 시가 진입(기본). Look-ahead 없음.
- 왕복 비용 0.30%(매수 0.15% + 매도 0.15%) 기본, 0.25/0.35% 민감도.
- 산출: 2026-setup-ab-backtest.md
"""
import os, math
import psycopg2
import pandas as pd
import numpy as np

TOP20 = {"263860","053800","092870","468530","340450","042510","170790","051160","052460","054920",
         "067920","290270","150900","010640","051630","489460","086040","950200","129920","134580"}
WIN_START = pd.Timestamp("2026-01-02")
WIN_END = pd.Timestamp("2026-12-30")
H1_END = pd.Timestamp("2026-06-30")
FEE_RT = 0.0030
FEE_SIDE = FEE_RT / 2

# ---------------------------------------------------------------- data
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.set_session(readonly=True, autocommit=True)
stocks = pd.read_sql("select code,name,market,listed_shares,is_admin_issue,is_trade_halt,market_warn from stocks where security_type='STOCK'", c)
codes = stocks["code"].tolist()
name_by = dict(zip(stocks["code"], stocks["name"]))
mkt_by = dict(zip(stocks["code"], stocks["market"]))
price = pd.read_sql("""select code,trade_date,open,high,low,close,change_pct,volume,trade_amount,market_cap,listed_shares,weight_per_share,amt_cap_ratio
from daily_price where code = any(%s) and trade_date >= '2025-09-01' order by code, trade_date""", c, params=(codes,))
met = pd.read_sql("""select code,trade_date,ma20,ma60,ma120,above_ma20,ma_aligned,amt_avg20,amt_ratio20,high_60d,is_new_high,rs20_pctl,rs20_vs_mkt,weight_rank,pct_from_high
from daily_metrics where code = any(%s) order by code, trade_date""", c, params=(codes,))
flow = pd.read_sql("""select code,trade_date,foreign_net,inst_net,individual_net,fin_inv_net,inv_trust_net,pension_net,pe_net
from daily_flow where code = any(%s) order by code, trade_date""", c, params=(codes,))
for d in (price, met, flow):
    d["trade_date"] = pd.to_datetime(d["trade_date"])

df = price.merge(met, on=["code","trade_date"], how="left").merge(flow, on=["code","trade_date"], how="left")
df = df.sort_values(["code","trade_date"]).reset_index(drop=True)

# RSI14 (Wilder)
def rsi_series(s):
    ch = s.diff()
    up = ch.clip(lower=0); dn = (-ch).clip(lower=0)
    au = up.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    ad = dn.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    rs = au / ad.replace(0, np.nan)
    return 100 - 100/(1+rs)
df["rsi"] = df.groupby("code", group_keys=False)["close"].apply(rsi_series)

g = df.groupby("code", group_keys=False)
df["prior_max_all"] = g["close"].transform(lambda s: s.shift(1).cummax())
df["dd_from_max"] = df["close"] / df["prior_max_all"] - 1

def wrank(s):
    a = s.values; o = np.empty(len(a))
    for i in range(len(a)):
        o[i] = 1 + (a[:i] > a[i]).sum()
    return pd.Series(o, index=s.index)
df["w_hist_rank"] = g["weight_per_share"].transform(wrank)

df["smart_net"] = df["foreign_net"].fillna(0) + df["inst_net"].fillna(0)
df["above_ma20_pct"] = df["close"]/df["ma20"] - 1
# 주체 교체(고점 대량 전환): 외+기 순매도 < 0 & 개인이 그 순매도분 이상 흡수 & |외+기| >= 거래대금 8% & MA20 이격 +20% 이상(고점 맥락)
df["rotation"] = (df["smart_net"] < 0) & (df["individual_net"] >= df["smart_net"].abs()) & \
                 (df["smart_net"].abs() >= 0.08 * df["trade_amount"]) & \
                 (df["close"] / df["ma20"] - 1 >= 0.20)

df["T"] = (df["amt_ratio20"] >= 500) & (df["weight_rank"] <= 5) & (df["rs20_pctl"] >= 90) & \
          (df["close"] > df["ma20"]) & (df["close"] > df["ma60"]) & (df["ma20"] >= df["ma60"])
df["in_univ"] = (df["market_cap"] >= 5e10) & (df["market_cap"] <= 1e12) & (df["amt_avg20"] >= 2e9) & (df["volume"] > 0)
df["floor_univ"] = (df["market_cap"] >= 5e10) & (df["amt_avg20"] >= 2e9) & (df["volume"] > 0)
df["bottom"] = df["dd_from_max"] <= -0.40
df["overheat20"] = (df["weight_per_share"] >= 20) | (df["change_pct"] >= 29.0) | (df["amt_cap_ratio"] >= 0.50)
df["overheat30"] = (df["weight_per_share"] >= 30) | (df["change_pct"] >= 29.5) | (df["amt_cap_ratio"] >= 0.50)
df["supply"] = (df["inst_net"] > 0) | (df["smart_net"] > 0)

# ---------------------------------------------------------------- signals
t_by_code = {}
for i in df.index[df["T"]]:
    t_by_code.setdefault(df.at[i, "code"], []).append(i)

A_rows = []   # first base bar (no T-trigger within prior 120 trading days)
for i in df.index[df["T"]]:
    code = df.at[i, "code"]
    prev = [j for j in t_by_code[code] if j < i]
    if not prev or (i - prev[-1]) > 120:
        A_rows.append(i)

A_all = df.loc[A_rows].copy()
A_all["signal_type"] = "A"
A_main = A_all[A_all["in_univ"]].copy()            # 기본 유니버스(시총 500억~1조, 거래대금 20억↑)
A_bottom = A_main[A_main["bottom"]].copy()          # + 바닥 조건(−40% 조정)
A_nocap = A_all[A_all["floor_univ"]].copy()         # 시총 상한 없는 변형

# B: re-ignition after T-trigger within 120 bars, pullback −15~−40%, amt>=200, 60d high, weight record top3
def scan_B(base_cond, pull=(-0.40, -0.15), rank_col="w_hist_rank", rank_max=3, suppress=60):
    cand = df.index[base_cond].tolist()
    res = []; lastB = {}
    for i in cand:
        if df.at[i, "trade_date"] < WIN_START or df.at[i, "trade_date"] > WIN_END:
            continue
        code = df.at[i, "code"]
        prev = [j for j in t_by_code.get(code, []) if j < i]
        if not prev:
            continue
        lastT = prev[-1]
        if i - lastT > 120:
            continue
        lb = lastB.get(code)
        if lb is not None and i - lb < suppress:
            continue
        cl = df.loc[lastT:i-1, "close"].values
        pk = cl.argmax(); dd = cl[pk:].min()/cl[pk] - 1
        if not (pull[0] <= dd <= pull[1]):
            continue
        res.append(i); lastB[code] = i
    sub = df.loc[res].copy()
    if len(sub): sub["pullback"] = [0]*len(sub)
    return sub

B_base_cond = (df["amt_ratio20"] >= 200) & (df["close"] >= df["high_60d"]) & (df["floor_univ"])
B_main = scan_B(B_base_cond & (df["w_hist_rank"] <= 3))
B_rank10 = scan_B(B_base_cond & (df["weight_rank"] <= 10))
B_wide = scan_B(B_base_cond & (df["w_hist_rank"] <= 3), pull=(-0.45, -0.10))

# annotate pullback depth for B
def attach_pull(sub):
    vals = []
    for i in sub.index:
        code = df.at[i, "code"]
        prev = [j for j in t_by_code.get(code, []) if j < i]
        lastT = prev[-1]
        cl = df.loc[lastT:i-1, "close"].values
        pk = cl.argmax(); vals.append(cl[pk:].min()/cl[pk] - 1)
    sub = sub.copy(); sub["pullback"] = vals
    return sub
if len(B_main): B_main = attach_pull(B_main)
if len(B_rank10): B_rank10 = attach_pull(B_rank10)
if len(B_wide): B_wide = attach_pull(B_wide)

# ---------------------------------------------------------------- per-code arrays for simulation
CODES = {}
for code, gg in df.groupby("code", sort=False):
    CODES[code] = dict(
        date=gg["trade_date"].values, idx=gg.index.values,
        open=gg["open"].values.astype(float), high=gg["high"].values.astype(float),
        low=gg["low"].values.astype(float), close=gg["close"].values.astype(float),
        ma20=gg["ma20"].values.astype(float), rsi=gg["rsi"].values.astype(float),
        rotation=gg["rotation"].values, amt_ratio20=gg["amt_ratio20"].values.astype(float),
        change_pct=gg["change_pct"].values.astype(float),
    )
pos_of = {}  # global idx -> local pos
for code, gg in df.groupby("code", sort=False):
    for p, gi in enumerate(gg.index.values):
        pos_of[gi] = p
code_of_idx = df["code"].values
date_of_idx = df["trade_date"].values

CAL = sorted(df.loc[(df["trade_date"] >= WIN_START) & (df["trade_date"] <= WIN_END), "trade_date"].unique())
CAL = pd.to_datetime(pd.Series(CAL))
cal_idx = {d: k for k, d in enumerate(CAL)}
close_pivot = df.pivot(index="trade_date", columns="code", values="close").reindex(CAL).ffill()

# ---------------------------------------------------------------- exit engine
def simulate(global_idx, stop_type, tp_mode="half", max_hold=40, entry_mode="next_open",
             use_rotation=True, fee_side=FEE_SIDE):
    """return dict or None (no entry). stop_type: 'base_low' | 'ma20_close'.
    tp_mode: 'half' | 'all' | 'none'.
    Rules (close-of-day decisions, executed at next day's open):
      - TP: RSI14>=75 or close/MA20-1>=+30%  -> sell 1/2 (half) or all (all)
      - rotation(주체교체): exit all
      - trend: B always close<MA20 -> exit all; A only after TP half done, close<MA20 -> exit all remainder
      - max hold: held>=max_hold days -> exit at next open
      - A hard stop: intraday low <= 기준봉 저가 -> exit at min(open, stop)
    """
    code = code_of_idx[global_idx]
    arr = CODES[code]
    p0 = pos_of[global_idx]; n = len(arr["close"])
    sig_close = arr["close"][p0]; sig_low = arr["low"][p0]
    if entry_mode == "next_open":
        if p0 + 1 >= n: return None
        e = p0 + 1
        if pd.Timestamp(arr["date"][e]) < WIN_START or pd.Timestamp(arr["date"][e]) > WIN_END: return None
        entry_raw = arr["open"][e]
        first_dec = e
    else:
        if p0 + 1 >= n: return None
        e = p0
        entry_raw = sig_close
        first_dec = p0 + 1
    if not entry_raw or entry_raw <= 0: return None
    stop = sig_low if stop_type == "base_low" else None
    stop_start = e if entry_mode == "next_open" else e + 1
    legs = []          # (date, frac, raw_price, reason)
    remaining = 1.0
    tp_done = False
    pending = None; pending_reason = None
    exited = False
    last_d = e
    for d in range(e, n):
        d_ts = pd.Timestamp(arr["date"][d]); last_d = d
        # 1) pending close-of-yesterday orders at today's open
        if pending and remaining > 1e-9:
            if pending == "half":
                f = min(0.5, remaining)
                legs.append((d_ts, f, arr["open"][d], pending_reason)); remaining -= f
                tp_done = True; last_d = d
            elif pending == "all":
                legs.append((d_ts, remaining, arr["open"][d], pending_reason)); remaining = 0.0; last_d = d
            pending = None; pending_reason = None
        # 2) hard stop intraday
        if stop is not None and d >= stop_start and remaining > 1e-9 and arr["low"][d] <= stop:
            px = min(arr["open"][d], stop)
            legs.append((d_ts, remaining, px, "손절(기준봉 저가)")); remaining = 0.0; last_d = d
        if remaining <= 1e-9:
            exited = True; break
        # 3) last data day -> mark at close
        if d == n - 1:
            legs.append((d_ts, remaining, arr["close"][d], "기간말 보유")); remaining = 0.0
            last_d = d; exited = True; break
        # 4) close-based decisions
        if d >= first_dec:
            reason = None
            # TP
            if tp_mode != "none" and not tp_done and (arr["rsi"][d] >= 75 or arr["close"][d]/arr["ma20"][d] - 1 >= 0.30):
                if tp_mode == "half":
                    pending = "half"; reason = "익절(과열) 1/2"
                else:
                    pending = "all"; reason = "익절(과열) 전량"
            # rotation
            if use_rotation and arr["rotation"][d]:
                pending = "all"; reason = "주체교체"
            # trend / stop
            if stop_type == "ma20_close" and arr["close"][d] < arr["ma20"][d]:
                if pending != "all":
                    pending = "all"; reason = "MA20 이탈"
            if stop_type == "base_low" and tp_done and arr["close"][d] < arr["ma20"][d]:
                if pending != "all":
                    pending = "all"; reason = "잔량 MA20 이탈"
            # max hold
            held = d - e + 1
            if held >= max_hold and pending != "all":
                pending = "all"; reason = "최대보유일"
            if pending:
                pending_reason = reason
    if not legs:
        return None
    # assemble
    factor = (1 - fee_side) / (1 + fee_side)
    gross = sum(f * px / entry_raw for _, f, px, _ in legs)
    net = gross * factor - 1.0
    exit_dates = [x[0] for x in legs]
    return dict(code=code, signal_date=pd.Timestamp(arr["date"][p0]), entry_date=pd.Timestamp(arr["date"][e]),
                entry_raw=float(entry_raw), legs=legs, net=net, gross=gross-1.0,
                hold_days=(exit_dates[-1] - pd.Timestamp(arr["date"][e])).days,
                hold_bars=int(last_d - e),
                exit_date=exit_dates[-1], final_reason=legs[-1][3],
                tp_done=any("익절" in l[3] for l in legs))

def run_variant(sig_df, stop_type, **kw):
    out = []
    for gi in sig_df.index:
        r = simulate(gi, stop_type, **kw)
        if r is None: continue
        r["sig"] = sig_df.loc[gi]
        out.append(r)
    return out

# ---------------------------------------------------------------- metrics
def fmt(x, d=2, pct=True, plus=False):
    if x is None: return "–"
    if isinstance(x, float) and (math.isnan(x)): return "–"
    if x == math.inf: return "∞"
    s = f"{x:+.{d}f}" if plus else f"{x:.{d}f}"
    return s + ("%" if pct else "")

def stats(trades):
    if not trades:
        return dict(N=0)
    nets = np.array([t["net"]*100 for t in trades])
    wins = nets[nets > 0]; losses = nets[nets <= 0]
    n = len(nets)
    avg = nets.mean(); wr = (nets > 0).mean()*100
    avw = wins.mean() if len(wins) else 0.0
    avl = losses.mean() if len(losses) else 0.0
    payoff = (avw/abs(avl)) if len(losses) and avl != 0 else (math.inf if len(wins) else 0.0)
    pf = (wins.sum()/abs(losses.sum())) if len(losses) and losses.sum() != 0 else (math.inf if len(wins) else 0.0)
    hold = np.mean([t["hold_bars"] for t in trades])
    return dict(N=n, wr=wr, avg=avg, med=float(np.median(nets)), avw=avw, avl=avl,
                payoff=payoff, pf=pf, hold=float(hold), best=float(nets.max()), worst=float(nets.min()),
                sumret=float(nets.sum()))

def portfolio(trades, slots, fee_side=FEE_SIDE):
    """Equal-weight max `slots` concurrent positions. Entry at open of trade entry_date;
    exits per trade legs. Signals beyond slots are skipped (priority: amt_ratio20 desc)."""
    if not trades: return None
    cal = list(CAL); ncal = len(cal)
    entries = {}; exit_events = {}; legs_by_trade = {}
    for ti, t in enumerate(trades):
        ed = t["entry_date"]
        if ed not in cal_idx: continue
        entries.setdefault(cal_idx[ed], []).append(ti)
        lg = []
        for (d_ts, frac, px, reason) in t["legs"]:
            kk = cal_idx.get(pd.Timestamp(d_ts), ncal-1)
            lg.append((kk, frac, px)); exit_events.setdefault(kk, []).append((ti, frac, px))
        legs_by_trade[ti] = lg
    for k in entries:
        entries[k].sort(key=lambda ti: (-float(trades[ti]["sig"].get("amt_ratio20", 0) or 0), ti))
    cash = 1.0; pos = {}; eq_curve = []; taken = 0; skipped = 0
    for k, d in enumerate(cal):
        # 1) exits scheduled at today's open/intraday for positions already open
        for (ti, frac, px) in exit_events.get(k, []):
            p = pos.get(ti)
            if p is None: continue
            f = min(frac, p["rem"])
            if f <= 0: continue
            cash += f * p["units"] * px * (1 - fee_side)
            p["rem"] -= f
            if p["rem"] <= 1e-9: del pos[ti]
        # 2) entries at today's open
        for ti in entries.get(k, []):
            if len(pos) >= slots:
                skipped += 1; continue
            eq = cash + sum(pp["rem"]*pp["units"]*pp["px"] for pp in pos.values())
            cap = min(eq / slots, cash)
            if cap <= 1e-9:
                skipped += 1; continue
            t = trades[ti]
            px_in = t["entry_raw"] * (1 + fee_side)
            units = cap / px_in
            cash -= cap
            row = close_pivot.at[d, t["code"]] if t["code"] in close_pivot.columns else np.nan
            px0 = float(row) if not pd.isna(row) else t["entry_raw"]
            pos[ti] = dict(units=units, rem=1.0, code=t["code"], px=px0); taken += 1
            # same-day exit legs (e.g. stop hit on entry day)
            for (kk, frac, px) in legs_by_trade.get(ti, []):
                if kk == k and ti in pos:
                    f = min(frac, pos[ti]["rem"])
                    if f > 0:
                        cash += f * units * px * (1 - fee_side)
                        pos[ti]["rem"] -= f
                        if pos[ti]["rem"] <= 1e-9: del pos[ti]
        # 3) mark to market at close
        eq = cash
        for p in pos.values():
            row = close_pivot.at[d, p["code"]] if p["code"] in close_pivot.columns else np.nan
            if not pd.isna(row): p["px"] = float(row)
            eq += p["rem"] * p["units"] * p["px"]
        eq_curve.append(eq)
    eqs = np.array(eq_curve)
    peak = np.maximum.accumulate(np.concatenate([[1.0], eqs]))
    dd = np.concatenate([[1.0], eqs]) / peak - 1
    mdd = dd.min()*100
    total = (eqs[-1] - 1)*100
    cagr = ((eqs[-1]) ** (252/len(cal)) - 1)*100
    s = pd.Series(eqs, index=cal)
    m = s.resample("ME").last()
    prev = 1.0; monthly = {}
    for ts, v in m.items():
        monthly[ts.strftime("%Y-%m")] = (v/prev - 1)*100
        prev = v
    return dict(total=total, cagr=cagr, mdd=mdd, taken=taken, skipped=skipped, monthly=monthly, eqs=eqs)

# ---------------------------------------------------------------- variant definitions
# (id, 설명, signal_df, stop_type, params)
variants = []
def addv(vid, label, sig_df, stop_type, **kw):
    variants.append(dict(id=vid, label=label, sig=sig_df, stop=stop_type, kw=kw))

addv("A1", "A 기본(유니버스 500억~1조·거래대금 20억↑, 분할익절·40일)", A_main, "base_low")
addv("A2", "A + 과열 리스크필터(무게20↑·상한가·회전율50%↑ 제외)", A_main[A_main["overheat20"] == False], "base_low")
addv("A3", "A + 과열 필터(무게30↑·상한가·회전율50%↑ 기준)", A_main[A_main["overheat30"] == False], "base_low")
addv("B1", "B 기본(기준봉 후 −15~−40% 조정→재점화, 손절 MA20)", B_main, "ma20_close")
addv("B2", "B + 수급 필터(당일 기관>0 또는 외+기>0)", B_main[B_main["supply"] == True], "ma20_close")
addv("B3", "B + 수급 + 과열 리스크필터", B_main[(B_main["supply"] == True) & (B_main["overheat20"] == False)], "ma20_close")
addv("B4", "B(무게 전종목 상위 10위 기준)", B_rank10, "ma20_close")
addv("B5", "B(무게 상위 10위) + 수급 필터", B_rank10[B_rank10["supply"] == True], "ma20_close")
# sensitivity
addv("S1", "A · 익절 전량(첫 과열 신호에 전량 청산)", A_main, "base_low", tp_mode="all")
addv("S2", "A · 익절 규칙 없음(손절·주체교체·MA20·40일만)", A_main, "base_low", tp_mode="none")
addv("S3", "A · 최대 보유 20일", A_main, "base_low", max_hold=20)
addv("S4", "A · 신호일 종가 진입", A_main, "base_low", entry_mode="signal_close")
addv("S5", "A · 시총 상한(1조) 없음", A_nocap, "base_low")
addv("S6", "A · 바닥조건(−40% 조정) 추가", A_bottom, "base_low")
addv("S7", "A · 주체교체 청산 규칙 제외", A_main, "base_low", use_rotation=False)
addv("S8", "B · 조정범위 완화(−45~−10%)", B_wide, "ma20_close")
addv("S9", "B · 신호일 종가 진입", B_main, "ma20_close", entry_mode="signal_close")
addv("S10", "B · 최대 보유 20일", B_main, "ma20_close", max_hold=20)
addv("S11", "B · 익절 전량", B_main, "ma20_close", tp_mode="all")
addv("S12", "B · 익절 규칙 없음", B_main, "ma20_close", tp_mode="none")

results = {}
for v in variants:
    tr = run_variant(v["sig"], v["stop"], **v["kw"])
    v["trades"] = tr
    v["st"] = stats(tr)
    v["pf5"] = portfolio(tr, 5) if tr else None
    v["pf10"] = portfolio(tr, 10) if tr else None
    results[v["id"]] = v

def split_stats(trades, key="all"):
    if key == "all": return trades
    if key == "not20": return [t for t in trades if t["code"] not in TOP20]
    if key == "top20": return [t for t in trades if t["code"] in TOP20]
    if key == "H1": return [t for t in trades if t["signal_date"] <= H1_END]
    if key == "H2": return [t for t in trades if t["signal_date"] > H1_END]

# ---------------------------------------------------------------- report
L = []
def w(s=""): L.append(s)

w("# 🧪 셋업 A·B 전체 종목 백테스트 (2026년)")
w()
w("- 작성: 2026-12-31 · 데이터: Supabase `stock-radar` (`daily_price`·`daily_metrics`·`daily_flow`·`stocks`) 2025-09-01~2026-12-30, 백테스트 구간 **2026-01-02~2026-12-30 (244거래일)**")
w("- 대상: Stock Radar DB의 **STOCK 472종목 전체** (DB에 수집된 전 종목 · ETF 제외). 상위 20종목(2026 하반기 상승률 TOP 20, `reports/2026-top20-supply-analysis.md`)은 별도 표시.")
w("- 원칙: 신호일 **종가 판정 → 다음 거래일 시가 진입**(기본) · 미래정보 없음. 비용 **왕복 0.30%**(매수 0.15%+매도 0.15%, 수수료·거래세·슬리피지 합산 가정) 차감 순수익. 투자 권유가 아닌 데이터 검증.")
w()

# --- section 1 rules
w("## 1. 규칙 코드화 (3장 가설 → 실제 계산식)")
w()
w("### 1-1. 셋업 A — 1차 기준봉 돌파")
w("| 구분 | 규칙 | 데이터 컬럼 |")
w("|---|---|---|")
w("| 유니버스 | 시가총액 **500억~1조 원**, 20일 평균 거래대금 **20억 원 이상**, 거래량>0 (관리종목·거래정지 flag는 DB 현재 스냅샷 기준 0건) | `market_cap`, `amt_avg20`, `volume` |")
w("| 트리거 T | `amt_ratio20 ≥ 500%` **그리고** `weight_rank ≤ 5` **그리고** 종가>MA20·종가>MA60·MA20≥MA60 **그리고** `rs20_pctl ≥ 90` | `amt_ratio20`, `weight_rank`, `ma20`, `ma60`, `rs20_pctl` |")
w("| 첫 기준봉 | 직전 **120거래일** 안에 T 트리거가 없던 날(에피소드의 첫 기준봉) | — |")
w("| 바닥조건(3-1 유니버스) | 종가 ≤ 직전 전체기간 최고 종가 × 0.60 (고점 대비 −40% 이상 조정) — **변형 S6**으로만 적용(아래 1-3 참고) | `close`, 직전 최고 |")
w()
w("### 1-2. 셋업 B — 2차 기준봉(재점화)")
w("| 구분 | 규칙 |")
w("|---|---|")
w("| 선행 기준봉 | 최근 **120거래일** 안에 T 트리거(기준봉)가 있고, 그 기준봉 이후 **고점 대비 저점 조정이 −15%~−40%** |")
w("| 재점화 트리거 | `amt_ratio20 ≥ 200%` **그리고** 종가 ≥ 60일 최고 종가(`close ≥ high_60d`, 60일 신고가) **그리고** 무게/주식수 이력 **Top 3** (`w_hist_rank ≤ 3`, `record_wt_top` 1~3위 경신과 동일 의미, 2025-09 이후 이력) |")
w("| 유니버스 | 시가총액 **500억 원 이상**, 20일 평균 거래대금 **20억 원 이상** (1차 기준봉 이후 시총이 커진 종목을 허용하기 위해 A의 1조 상한은 적용하지 않음) |")
w("| 중복 방지 | 직전 B 신호로부터 60거래일 경과 |")
w("| 변형 B4·B5 | 무게 기록 Top3 대신 **전종목 무게 순위 `weight_rank ≤ 10`**(\"무게수 상위\") 사용 |")
w()
w("### 1-3. 청산 규칙")
w("| 규칙 | 내용 |")
w("|---|---|")
w("| 진입 | 신호일 종가 판정 → **다음 거래일 시가** 진입 (민감도 S4·S9: 신호일 종가 진입) |")
w("| 손절 A | 장중 **기준봉 당일 저가** 이탈 → `min(당일 시가, 기준봉 저가)`에 청산 |")
w("| 손절 B | 종가 < MA20 → 다음 거래일 시가 청산 |")
w("| 익절(과열) | 종가 기준 **RSI14 ≥ 75 또는 종가/MA20−1 ≥ +30%** → 다음 거래일 시가에 **1/2 분할**(기본) · 전량(S1·S11·B 익절 전량 변형) · 없음(S2·S12) |")
w("| 주체교체(고점 대량 전환) | 외+기 순매도 < 0 & 개인 순매수 ≥ |외+기| & |외+기| ≥ 당일 거래대금×8% & 종가/MA20−1 ≥ +20% → 다음 시가 전량 청산 |")
w("| 잔량 추세이탈 | A: 분할익절 후 **잔량은 종가 < MA20**이면 다음 시가 청산. B: 처음부터 종가<MA20 손절 |")
w("| 최대 보유 | **40거래일**(기본) · 20거래일 변형(S3·S10) → 다음 시가 청산 |")
w("| 기간말 | 2026-12-30까지 청산 안 되면 12-30 종가로 평가(기간말 보유) |")
w()
w("### 1-4. 시그널 신호 개수(필터 단계별)")
w(f"- 2026년 T 트리거(조건만): **{int((df['T'] & (df['trade_date']>=WIN_START) & (df['trade_date']<=WIN_END)).sum())}행 / {df.loc[df['T'] & (df['trade_date']>=WIN_START), 'code'].nunique()}종목**")
w(f"- 그중 첫 기준봉(직전 120거래일 T 없음): **{len(A_all)}건**")
w(f"- A 기본 유니버스(시총 500억~1조·거래대금 20억↑): **{len(A_main)}건** (H1 {int((A_main['trade_date']<=H1_END).sum())} / H2 {int((A_main['trade_date']>H1_END).sum())})")
w(f"- A + 바닥조건(−40% 조정): **{len(A_bottom)}건** → 사례가 너무 적어 기본 룰에서 제외(변형 S6)")
w(f"- A 시총상한 없음: **{len(A_nocap)}건** (변형 S5)")
w(f"- B 기본: **{len(B_main)}건** (H1 {int((B_main['trade_date']<=H1_END).sum())} / H2 {int((B_main['trade_date']>H1_END).sum())}) · 무게순위≤10 변형: **{len(B_rank10)}건** · 조정범위 완화: **{len(B_wide)}건**")
w()

# --- section 2 headline table
w("## 2. 핵심 비교 — 변형별 성과 (전체 신호, 순수익 기준)")
w()
w("| 변형 | N | 승률 | 평균 수익률 | 평균 이익 / 평균 손실 | 손익비 | Profit Factor | 평균 보유(거래일) | 5종목 포트 총수익 / CAGR / MDD | 10종목 포트 총수익 / CAGR / MDD |")
w("|---|---:|---:|---:|---:|---:|---:|---:|---|---|")
def pf_cell(p):
    if p is None: return "–"
    return f"{p['total']:+.1f}% / {p['cagr']:+.1f}% / {p['mdd']:.1f}%"
for vid in ["A1","A2","A3","B1","B2","B3","B4","B5"]:
    v = results[vid]; s = v["st"]
    if s["N"] == 0:
        w(f"| {vid} {v['label']} | 0 | – | – | – | – | – | – | – | – |"); continue
    w(f"| **{vid}** {v['label']} | {s['N']} | {s['wr']:.1f}% | {s['avg']:+.2f}% | {s['avw']:+.2f}% / {s['avl']:+.2f}% | {fmt(s['payoff'])} | {fmt(s['pf'])} | {s['hold']:.1f} | {pf_cell(v['pf5'])} | {pf_cell(v['pf10'])} |")
w()
w("*(포트: 최대 N종목 동시보유·동일비중·현금 비중 허용. 같은 날 신호가 빈 슬롯보다 많으면 `amt_ratio20` 큰 순으로 채움. 진입·청산 시점은 거래 단위와 동일)*")
w()

# --- sensitivity
w("### 2-1. 민감도(변형) 결과")
w("| 변형 | N | 승률 | 평균 수익률 | 손익비 | PF | 평균 보유 | 5종목 포트 총수익 / CAGR / MDD |")
w("|---|---:|---:|---:|---:|---:|---:|---|")
for vid in ["A1"] + [f"S{i}" for i in range(1,8)] + ["B1"] + [f"S{i}" for i in range(8,13)] + ["B4"]:
    v = results[vid]; s = v["st"]
    if s["N"] == 0:
        w(f"| {vid} {v['label']} | 0 | – | – | – | – | – | – |"); continue
    w(f"| {vid} {v['label']} | {s['N']} | {s['wr']:.1f}% | {s['avg']:+.2f}% | {fmt(s['payoff'])} | {fmt(s['pf'])} | {s['hold']:.1f} | {pf_cell(v['pf5'])} |")
w()

# --- fee sensitivity
w("### 2-2. 비용 가정 민감도 (A1·B1 평균 순수익률)")
w("| 왕복 비용 | A1 N | A1 평균 | B1 N | B1 평균 | A1 PF | B1 PF |")
w("|---|---:|---:|---:|---:|---:|---:|")
for rt in (0.0025, 0.0030, 0.0035):
    row = []
    for vid in ("A1","B1"):
        tr = results[vid]["trades"]
        nets = []
        # recompute net with different fee: gross from legs
        for t in tr:
            gross = sum(f*px/t["entry_raw"] for _, f, px, _ in t["legs"])
            nets.append((gross*(1-rt/2)/(1+rt/2)-1)*100)
        nets = np.array(nets)
        wins = nets[nets>0]; losses = nets[nets<=0]
        pf = wins.sum()/abs(losses.sum()) if len(losses) and losses.sum()!=0 else math.inf
        row += [len(nets), nets.mean() if len(nets) else float('nan'), pf]
    w(f"| {rt*100:.2f}% | {row[0]} | {row[1]:+.2f}% | {row[3]} | {row[4]:+.2f}% | {fmt(row[2])} | {fmt(row[5])} |")
w()

# --- section 3 splits
w("## 3. 편향 검증 — TOP20 제외 / H1·H2 분리")
w()
w("| 변형 | 구분 | N | 승률 | 평균 수익률 | 손익비 | PF | 평균 보유 |")
w("|---|---|---:|---:|---:|---:|---:|---:|")
for vid in ["A1","A2","B1","B2","B4"]:
    v = results[vid]
    for key, lab in [("all","전체"),("not20","TOP20 제외"),("top20","TOP20만"),("H1","H1(1~6월 신호)"),("H2","H2(7~12월 신호)")]:
        s = stats(split_stats(v["trades"], key))
        if s["N"] == 0:
            w(f"| {vid} | {lab} | 0 | – | – | – | – | – |"); continue
        w(f"| {vid} | {lab} | {s['N']} | {s['wr']:.1f}% | {s['avg']:+.2f}% | {fmt(s['payoff'])} | {fmt(s['pf'])} | {s['hold']:.1f} |")
    w("|  |  |  |  |  |  |  |  |")
w()
# portfolio with TOP20 excluded & by half for main variants
w("### 3-1. 포트폴리오(5종목) TOP20 제외 / H1·H2 분리")
w("| 변형·구분 | 거래 수(체결) | 총수익률 | CAGR | MDD |")
w("|---|---:|---:|---:|---:|")
for vid in ["A1","B1","B4"]:
    v = results[vid]
    for key, lab in [("all","전체"),("not20","TOP20 제외"),("H1","H1 신호만"),("H2","H2 신호만")]:
        tr = split_stats(v["trades"], key)
        p = portfolio(tr, 5) if tr else None
        if p is None:
            w(f"| {vid} {lab} | 0 | – | – | – |"); continue
        w(f"| {vid} {lab} | {p['taken']} | {p['total']:+.1f}% | {p['cagr']:+.1f}% | {p['mdd']:.1f}% |")
w()

# --- monthly
w("## 4. 월별 손익 분포")
w()
w("### 4-1. 5종목 포트폴리오 월수익률 (A1 / B1 / B4)")
w("| 월 | A1 | B1 | B4 |")
w("|---|---:|---:|---:|")
for mth in [d.strftime("%Y-%m") for d in pd.date_range("2026-01-01","2026-12-01",freq="MS")]:
    cells = []
    for vid in ("A1","B1","B4"):
        p = results[vid]["pf5"]
        cells.append(f"{p['monthly'].get(mth, 0.0):+.2f}%" if p else "–")
    w(f"| {mth} | {cells[0]} | {cells[1]} | {cells[2]} |")
w()
w("### 4-2. 거래 단위 월별 통계 (청산월 기준, A1·B1·B4 합산 아님 — 각각)")
w("| 월 | A1 N / 평균 | B1 N / 평균 | B4 N / 평균 |")
w("|---|---|---|---|")
by_month = {}
for vid in ("A1","B1","B4"):
    mm = {}
    for t in results[vid]["trades"]:
        k = t["exit_date"].strftime("%Y-%m")
        mm.setdefault(k, []).append(t["net"]*100)
    by_month[vid] = mm
for mth in [d.strftime("%Y-%m") for d in pd.date_range("2026-01-01","2026-12-01",freq="MS")]:
    cells = []
    for vid in ("A1","B1","B4"):
        a = by_month[vid].get(mth, [])
        cells.append(f"{len(a)}건 / {np.mean(a):+.2f}%" if a else "0건 / –")
    w(f"| {mth} | {cells[0]} | {cells[1]} | {cells[2]} |")
w()

# --- examples
def trade_rows(trades, reverse=False, n=5):
    ts = sorted(trades, key=lambda t: t["net"], reverse=reverse)[:n]
    out = []
    for t in ts:
        legs = t["legs"]
        exit_desc = "; ".join([f"{pd.Timestamp(d).strftime('%m-%d')} {px:,.0f}원 {r}×{f:.2f}" for d, f, px, r in legs])
        out.append((t["code"], name_by.get(t["code"], ""), t["signal_date"].strftime("%Y-%m-%d"), t["entry_date"].strftime("%Y-%m-%d"),
                    t["entry_raw"], exit_desc, t["net"]*100, t["hold_bars"]))
    return out

w("## 5. 대표 성공·실패 거래 (A1·B1·B4 전체 신호 합산)")
allmain = results["A1"]["trades"] + results["B1"]["trades"]
w("*(A1·B1 거래 합산, 동일 종목·날짜 중복 없음)*")
w("### 5-1. 성공 TOP 5")
w("| 코드 | 종목 | 신호일 | 진입일 | 진입가 | 청산 로그(일·가격·사유·비중) | 순수익률 | 보유(거래일) |")
w("|---|---|---|---|---:|---|---:|---:|")
for code, nm, sd, ed, ep, ex, net, hb in trade_rows(allmain, reverse=True, n=5):
    w(f"| {code} | {nm} | {sd} | {ed} | {ep:,.0f} | {ex} | {net:+.2f}% | {hb} |")
w()
w("### 5-2. 실패 TOP 5")
w("| 코드 | 종목 | 신호일 | 진입일 | 진입가 | 청산 로그(일·가격·사유·비중) | 순수익률 | 보유(거래일) |")
w("|---|---|---|---|---:|---|---:|---:|")
for code, nm, sd, ed, ep, ex, net, hb in trade_rows(allmain, reverse=False, n=5):
    w(f"| {code} | {nm} | {sd} | {ed} | {ep:,.0f} | {ex} | {net:+.2f}% | {hb} |")
w()

# --- exit reason distribution
w("## 6. 청산 사유 분포 (건수 / 평균 순수익률)")
w("| 변형 | 손절(기준봉 저가) | MA20 이탈 | 익절(과열) | 주체교체 | 최대보유일 | 기간말 보유 |")
w("|---|---:|---:|---:|---:|---:|---:|")
for vid in ["A1","A2","B1","B2","B4"]:
    tr = results[vid]["trades"]
    cats = ["손절(기준봉 저가)", "MA20 이탈", "익절", "주체교체", "최대보유일", "기간말 보유"]
    cells = []
    for cc in cats:
        sub = [t["net"]*100 for t in tr if cc in t["final_reason"]]
        cells.append(f"{len(sub)}건 / {np.mean(sub):+.2f}%" if sub else "0건")
    w(f"| {vid} | " + " | ".join(cells) + " |")
w()

w()
w("*(주체교체 발동 건수는 최종 청산 사유 기준이며, 분할 익절 후 잔량이 다른 사유로 청산된 경우는 그 사유로 집계됨)*")
w()

# --- top20 note
w("## 7. TOP 20 종목에서의 신호 확인")
w("| 변형 | TOP20 포함 신호 | TOP20 종목 코드 |")
w("|---|---|---|")
for vid in ["A1","B1","B4"]:
    tr = results[vid]["trades"]
    c20 = [t["code"] for t in tr if t["code"] in TOP20]
    w(f"| {vid} | {len(c20)}건 | {', '.join(sorted(set(c20))) if c20 else '–'} |")
w()

# --- appendix: trade list (main variants)
w("## 부록 A. 전체 거래 목록 (A1 / B1 / B4)")
for vid in ("A1","B1","B4"):
    tr = results[vid]["trades"]
    w(f"### {vid} {results[vid]['label']} — {len(tr)}건")
    if not tr:
        w("(거래 없음)"); w(); continue
    w("| # | 신호일 | 코드 | 종목 | 시총(억) | amt_ratio20 | weight_rank | rs20 | 무게 | 진입일 | 진입가 | 최종청산일 | 최종사유 | 순수익률 | 보유 |")
    w("|---:|---|---|---|---:|---:|---:|---:|---:|---|---:|---|---|---:|---:|")
    for k, t in enumerate(sorted(tr, key=lambda x: (x["signal_date"], x["code"])), 1):
        s = t["sig"]
        w(f"| {k} | {t['signal_date'].strftime('%Y-%m-%d')} | {t['code']} | {name_by.get(t['code'],'')} | {float(s['market_cap'])/1e8:.0f} | {float(s['amt_ratio20']):.0f} | {int(s['weight_rank'])} | {float(s['rs20_pctl']):.1f} | {float(s['weight_per_share']):.1f} | {t['entry_date'].strftime('%Y-%m-%d')} | {t['entry_raw']:,.0f} | {t['exit_date'].strftime('%Y-%m-%d')} | {t['final_reason']} | {t['net']*100:+.2f}% | {t['hold_bars']} |")
    w()

w("## 부록 B. 계산 메모·한계")
w("- 데이터: `daily_price`·`daily_flow` 2025-09-01~2026-12-30, `daily_metrics` 2026-01-02~2026-12-30(244거래일). 지표(MA·RS20·amt_ratio20·weight_rank·high_60d)는 DB `daily_metrics`를 그대로 사용.")
w("- RSI14는 `daily_price.close`로 Wilder 방식 직접 계산(2025-09부터 워밍업). 무게 이력 순위(`w_hist_rank`)는 2025-09-01부터 그날까지의 자기 이력에서 당일 무게/주식수의 순위(당일 포함) → `record_wt_top` 1~3위 경신과 같은 의미(미래 정보 아님).")
w("- 유니버스는 Stock Radar DB에 수집된 STOCK 472종목(ETF 제외). KRX 전체 상장사(약 2,500개)가 아니므로 소형·저유동 종목이 일부 빠져 있을 수 있다(DB 수집 유니버스 기준).")
w("- 관리종목·거래정지 flag는 `stocks`의 현재 스냅샷이며 2026년 중 이력이 없어 과거 시점 판정에는 쓰지 못했다(현재 flag 0건). 거래량 0인 날은 유니버스에서 제외.")
w("- 진입은 신호일 종가 판정 후 다음 거래일 시가. 상한가 잠김 등으로 시가에 체결되지 못하는 경우는 반영하지 않았다(비용 0.30%에 슬리피지 일부 포함 가정).")
w("- 바닥조건(고점 대비 −40%)은 미래의 'H1 고점'을 알 수 없으므로 직전 전체기간 최고 종가 기준으로 근사했고, 이 조건을 넣으면 A 신호가 2건뿐이라 변형(S6)으로 분리했다.")
w("- B의 '1차 기준봉'은 A의 트리거 T(유니버스 무관)로 정의했다. 3장의 2차 기준봉 12개 예시(안랩 11/25 등)는 저자가 눈으로 고른 날로, 엄격한 T 조건을 만족하지 않는 예(안랩 10/06 weight_rank 12, 지니언스 08/28 rs20 79.8 등)가 있어 본 백테스트의 B 신호와 1:1로 같지 않다.")
w("- 표본이 작다(신호 수십 건·B는 H2 6건 내외). 통계적 유의성 판단에는 부족하므로 방향성 참고용으로만 봐야 한다.")
w("- 비용 민감도(2-2): 왕복 0.25/0.35%로 바꿔도 결론 방향은 유지되는지 함께 표기.")

# write
txt = "\n".join(L) + "\n"
open("2026-setup-ab-backtest.md", "w", encoding="utf-8").write(txt)
print("WROTE", len(txt), "chars;", "A1 trades", len(results["A1"]["trades"]), "B1", len(results["B1"]["trades"]), "B4", len(results["B4"]["trades"]))
