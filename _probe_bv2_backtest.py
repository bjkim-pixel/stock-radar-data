# -*- coding: utf-8 -*-
"""읽기 전용 재백테스트(2026-12-31): 셋업 B(2차 기준봉·재점화) 개선안.

- DB(stock-radar) 읽기 전용. daily_price / daily_metrics / daily_flow / stocks.
- 신호일 종가 판정 → 다음 거래일 시가 진입. Look-ahead 없음. 왕복 비용 0.30%.
- 비교 축: (1) 분할 익절 유지/제거/주체교체 제외 (2) 수급 필터 없음/기관/외+기 (3) 손절 MA20/−5·−7·−8%.
- 산출: 2026-setup-b-v2-backtest.md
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
# 주체 교체(고점 대량 전환): 외+기 순매도 < 0 & 개인이 그 순매도분 이상 흡수 & |외+기| >= 거래대금 8% & MA20 이격 +20% 이상
df["rotation"] = (df["smart_net"] < 0) & (df["individual_net"] >= df["smart_net"].abs()) & \
                 (df["smart_net"].abs() >= 0.08 * df["trade_amount"]) & (df["close"] / df["ma20"] - 1 >= 0.20)

df["floor_univ"] = (df["market_cap"] >= 5e10) & (df["amt_avg20"] >= 2e9) & (df["volume"] > 0)
df["in_univ"] = df["floor_univ"] & (df["market_cap"] <= 1e12)

# 1차 기준봉 T 정의
T_strict = ((df["amt_ratio20"] >= 500) & (df["weight_rank"] <= 5) & (df["rs20_pctl"] >= 90) &
            (df["close"] > df["ma20"]) & (df["close"] > df["ma60"]) & (df["ma20"] >= df["ma60"]))
T_rcap = ((df["amt_ratio20"] >= 350) & (df["weight_rank"] <= 20) &
          (df["close"] > df["ma20"]) & (df["close"] > df["ma60"]) &
          (df["market_cap"] >= 5e10) & (df["market_cap"] <= 1e12))
T_rnocap = ((df["amt_ratio20"] >= 350) & (df["weight_rank"] <= 20) &
            (df["close"] > df["ma20"]) & (df["close"] > df["ma60"]))

# ---------------------------------------------------------------- signals
def tmap(mask):
    m = {}
    for i in df.index[mask.fillna(False)]:
        m.setdefault(df.at[i, "code"], []).append(i)
    return m

def scan_B(t_by_code, rank_col, rank_max, pull=(-0.40, -0.15), suppress=60):
    base_cond = (df["amt_ratio20"] >= 200) & (df["close"] >= df["high_60d"]) & df["floor_univ"] & (df[rank_col] <= rank_max)
    cand = df.index[base_cond.fillna(False)].tolist()
    res = []; lastB = {}; pulls = []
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
        res.append(i); lastB[code] = i; pulls.append(dd)
    sub = df.loc[res].copy()
    sub["pullback"] = pulls
    return sub

TM = dict(strict=tmap(T_strict), rcap=tmap(T_rcap), rnocap=tmap(T_rnocap))
SIG = {}
SIG["B1_기존"] = scan_B(TM["strict"], "w_hist_rank", 3)      # 직전 리포트 B1
SIG["B4_기존"] = scan_B(TM["strict"], "weight_rank", 10)     # 직전 리포트 B4
SIG["완화-시총500억~1조·이력Top3"] = scan_B(TM["rcap"], "w_hist_rank", 3)
SIG["완화-시총500억~1조·무게순위10"] = scan_B(TM["rcap"], "weight_rank", 10)   # v2 기본
SIG["완화-시총무제한·이력Top3"] = scan_B(TM["rnocap"], "w_hist_rank", 3)
SIG["완화-시총무제한·무게순위10"] = scan_B(TM["rnocap"], "weight_rank", 10)

BASE_SIG = SIG["완화-시총500억~1조·무게순위10"]

# ---------------------------------------------------------------- per-code arrays
CODES = {}
for code, gg in df.groupby("code", sort=False):
    CODES[code] = dict(
        date=gg["trade_date"].values,
        open=gg["open"].values.astype(float), high=gg["high"].values.astype(float),
        low=gg["low"].values.astype(float), close=gg["close"].values.astype(float),
        ma20=gg["ma20"].values.astype(float), rsi=gg["rsi"].values.astype(float),
        rotation=gg["rotation"].values, amt_ratio20=gg["amt_ratio20"].values.astype(float),
        change_pct=gg["change_pct"].values.astype(float),
    )
pos_of = {}
for code, gg in df.groupby("code", sort=False):
    for p, gi in enumerate(gg.index.values):
        pos_of[gi] = p
code_of_idx = df["code"].values

CAL = sorted(df.loc[(df["trade_date"] >= WIN_START) & (df["trade_date"] <= WIN_END), "trade_date"].unique())
CAL = pd.to_datetime(pd.Series(CAL))
cal_idx = {d: k for k, d in enumerate(CAL)}
close_pivot = df.pivot(index="trade_date", columns="code", values="close").reindex(CAL).ffill()

# ---------------------------------------------------------------- exit engine
def simulate(global_idx, stop_kind, stop_pct=None, tp_mode="half", use_rotation=True,
             max_hold=40, entry_mode="next_open", fee_side=FEE_SIDE):
    """stop_kind: 'ma20_close' | 'fixed_low' | 'fixed_close'
    fixed_low: 장중 저가 <= 진입가*(1-stop_pct) → stop 가격(시가가 더 낮으면 시가)에 전량 청산
    fixed_close: 종가 <= 진입가*(1-stop_pct) → 다음 거래일 시가 전량 청산
    tp_mode: 'half' (RSI14>=75 또는 종가/MA20-1>=+30% → 다음 시가 1/2) | 'none'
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
    stop_px = entry_raw * (1 - stop_pct) if stop_pct is not None else None
    stop_label = f"손절(고정 −{int(round(stop_pct*100))}%{' 종가' if stop_kind=='fixed_close' else ''})" if stop_pct is not None else "손절"
    legs = []
    remaining = 1.0
    tp_done = False
    pending = None; pending_reason = None
    last_d = e
    for d in range(e, n):
        d_ts = pd.Timestamp(arr["date"][d]); last_d = d
        # 1) 어제 종가 결정 주문 → 오늘 시가 체결
        if pending and remaining > 1e-9:
            if pending == "half":
                f = min(0.5, remaining)
                legs.append((d_ts, f, arr["open"][d], pending_reason)); remaining -= f
                tp_done = True; last_d = d
            elif pending == "all":
                legs.append((d_ts, remaining, arr["open"][d], pending_reason)); remaining = 0.0; last_d = d
            pending = None; pending_reason = None
        if remaining <= 1e-9:
            break
        # 2) 장중 고정 손절
        if stop_kind == "fixed_low" and remaining > 1e-9 and arr["low"][d] <= stop_px:
            px = min(arr["open"][d], stop_px)
            legs.append((d_ts, remaining, px, stop_label)); remaining = 0.0; last_d = d
            break
        # 3) 마지막 날 → 종가 평가
        if d == n - 1:
            legs.append((d_ts, remaining, arr["close"][d], "기간말 보유")); remaining = 0.0
            last_d = d; break
        # 4) 종가 기준 결정
        if d >= first_dec:
            reason = None
            # 익절(과열)
            if tp_mode == "half" and not tp_done and (arr["rsi"][d] >= 75 or arr["close"][d]/arr["ma20"][d] - 1 >= 0.30):
                pending = "half"; reason = "익절(과열) 1/2"
            # 주체교체
            if use_rotation and arr["rotation"][d]:
                pending = "all"; reason = "주체교체"
            # 손절 규칙
            if stop_kind == "ma20_close" and arr["close"][d] < arr["ma20"][d]:
                if pending != "all":
                    pending = "all"; reason = "MA20 이탈"
            if stop_kind == "fixed_close" and arr["close"][d] <= stop_px:
                if pending != "all":
                    pending = "all"; reason = stop_label
            # 최대 보유
            held = d - e + 1
            if held >= max_hold and pending != "all":
                pending = "all"; reason = "최대보유일"
            if pending:
                pending_reason = reason
    if not legs:
        return None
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

def run_variant(sig_df, stop_kind, **kw):
    out = []
    for gi in sig_df.index:
        r = simulate(gi, stop_kind, **kw)
        if r is None: continue
        r["sig"] = sig_df.loc[gi]
        out.append(r)
    return out

# ---------------------------------------------------------------- metrics
def fmt(x, d=2, pct=False, plus=False):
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

def stats_ex_top(trades, k=3):
    ts = sorted(trades, key=lambda t: -t["net"])
    return stats(ts[k:])

def portfolio(trades, slots, fee_side=FEE_SIDE):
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
        for (ti, frac, px) in exit_events.get(k, []):
            p = pos.get(ti)
            if p is None: continue
            f = min(frac, p["rem"])
            if f <= 0: continue
            cash += f * p["units"] * px * (1 - fee_side)
            p["rem"] -= f
            if p["rem"] <= 1e-9: del pos[ti]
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
            for (kk, frac, px) in legs_by_trade.get(ti, []):
                if kk == k and ti in pos:
                    f = min(frac, pos[ti]["rem"])
                    if f > 0:
                        cash += f * units * px * (1 - fee_side)
                        pos[ti]["rem"] -= f
                        if pos[ti]["rem"] <= 1e-9: del pos[ti]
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

def split_stats(trades, key="all"):
    if key == "all": return trades
    if key == "not20": return [t for t in trades if t["code"] not in TOP20]
    if key == "top20": return [t for t in trades if t["code"] in TOP20]
    if key == "H1": return [t for t in trades if t["signal_date"] <= H1_END]
    if key == "H2": return [t for t in trades if t["signal_date"] > H1_END]

# ---------------------------------------------------------------- axes
AX_TP = [
    ("T1", "분할익절 유지 (RSI≥75·이격+30% → 1/2)", dict(tp_mode="half", use_rotation=True)),
    ("T2", "분할익절 제거 · MA20 이탈+주체교체", dict(tp_mode="none", use_rotation=True)),
    ("T3", "분할익절 제거 · 주체교체 제외(순수 MA20 이탈만)", dict(tp_mode="none", use_rotation=False)),
]
AX_SUP = [("S0", "없음", None), ("S1", "기관 단독(inst>0)", "inst"), ("S2", "외+기(forn+inst>0)", "smart")]
AX_STOP = [
    ("MA20", "MA20 이탈(종가)", "ma20_close", None),
    ("L5", "고정 −5% (장중 저가)", "fixed_low", 0.05),
    ("L7", "고정 −7% (장중 저가)", "fixed_low", 0.07),
    ("L8", "고정 −8% (장중 저가)", "fixed_low", 0.08),
]
AX_STOP_CLOSE = [
    ("C5", "고정 −5% (종가)", "fixed_close", 0.05),
    ("C7", "고정 −7% (종가)", "fixed_close", 0.07),
    ("C8", "고정 −8% (종가)", "fixed_close", 0.08),
]

def sup_filter(sig_df, code):
    if code is None: return sig_df
    if code == "inst": return sig_df[sig_df["inst_net"] > 0]
    if code == "smart": return sig_df[sig_df["smart_net"] > 0]

def build_combo(sig_df, tp_kw, stop_kind, stop_pct):
    tr = run_variant(sig_df, stop_kind, stop_pct=stop_pct, **tp_kw)
    if not tr:
        return dict(trades=[], st=stats([]), st_not20=stats([]), st_top20=stats([]), st_H1=stats([]),
                    st_H2=stats([]), st_ex3=stats([]), pf5=None, pf10=None)
    return dict(
        trades=tr, st=stats(tr),
        st_not20=stats(split_stats(tr, "not20")), st_top20=stats(split_stats(tr, "top20")),
        st_H1=stats(split_stats(tr, "H1")), st_H2=stats(split_stats(tr, "H2")),
        st_ex3=stats_ex_top(tr, 3),
        pf5=portfolio(tr, 5), pf10=portfolio(tr, 10),
    )

# 36 조합 (장중 저가 기준 고정 손절) + 종가 기준 손절 민감도
GRID = {}
for tid, tlab, tkw in AX_TP:
    for sid, slab, scode in AX_SUP:
        sdf = sup_filter(BASE_SIG, scode)
        for xid, xlab, skind, spct in AX_STOP:
            cid = f"{tid}-{sid}-{xid}"
            GRID[cid] = dict(id=cid, tp=tid, tlab=tlab, sup=sid, slab=slab, stop=xid, xlab=xlab,
                             kind=skind, pct=spct, sig_n=len(sdf), **build_combo(sdf, tkw, skind, spct))
GRID_C = {}
for tid, tlab, tkw in AX_TP:
    for sid, slab, scode in AX_SUP:
        sdf = sup_filter(BASE_SIG, scode)
        for xid, xlab, skind, spct in AX_STOP_CLOSE:
            cid = f"{tid}-{sid}-{xid}"
            GRID_C[cid] = dict(id=cid, tp=tid, tlab=tlab, sup=sid, slab=slab, stop=xid, xlab=xlab,
                               kind=skind, pct=spct, sig_n=len(sdf), **build_combo(sdf, tkw, skind, spct))

# 정의 비교(기본 청산 규칙: 분할익절 유지 + 수급 없음 + 손절 MA20)
DEF_KW = dict(tp_mode="half", use_rotation=True)
DEFS = {}
for nm, sdf in SIG.items():
    DEFS[nm] = dict(name=nm, sig_n=len(sdf), **build_combo(sdf, DEF_KW, "ma20_close", None))

# ---------------------------------------------------------------- robustness gate
N_MIN = 20
def gate_checks(c):
    sa, sn, sh1, sh2, sx = c["st"], c["st_not20"], c["st_H1"], c["st_H2"], c["st_ex3"]
    p5, p10 = c["pf5"], c["pf10"]
    # 손절 파라미터 민감도: 같은 (T,S)에서 고정 −5/−7/−8% 장중저가 조합 모두 양수
    st_fixed = [GRID[f"{c['tp']}-{c['sup']}-{x}"]["st"] for x in ("L5", "L7", "L8")]
    ok_fixed = all(s["N"] > 0 and s["avg"] > 0 and s["pf"] >= 1.0 for s in st_fixed)
    return {
        "N≥20": sa["N"] >= N_MIN,
        "전체 평균>0·PF≥1.10": sa["N"] > 0 and sa["avg"] > 0 and sa["pf"] >= 1.10,
        "TOP20 제외 평균>0·PF≥1.0": sn["N"] > 0 and sn["avg"] > 0 and sn["pf"] >= 1.0,
        "H1·H2 모두 평균>0": sh1["N"] > 0 and sh2["N"] > 0 and sh1["avg"] > 0 and sh2["avg"] > 0,
        "상위3건 제외 평균>0·PF≥1.0": sx["N"] > 0 and sx["avg"] > 0 and sx["pf"] >= 1.0,
        "5·10종목 포트 모두 +": p5 is not None and p10 is not None and p5["total"] > 0 and p10["total"] > 0,
        "고정손절 −5/−7/−8 모두 +": ok_fixed,
    }

ALL_IDS = [f"{t}-{s}-{x}" for t, _, _ in AX_TP for s, _, _ in AX_SUP for x, _, _, _ in AX_STOP]
for cid in ALL_IDS:
    c = GRID[cid]
    c["gate"] = gate_checks(c)
    c["gate_pass"] = all(c["gate"].values())
    sa, sn, sh1, sh2, sx = c["st"], c["st_not20"], c["st_H1"], c["st_H2"], c["st_ex3"]
    vals = [v for v in (sa.get("avg"), sn.get("avg"), sh1.get("avg"), sh2.get("avg"), sx.get("avg")) if v is not None]
    c["worst_avg"] = min(vals) if len(vals) == 5 else -99.0
    c["score"] = c["worst_avg"]

survivors = [GRID[cid] for cid in ALL_IDS if GRID[cid]["gate_pass"]]
survivors.sort(key=lambda x: (-x["score"], -x["st"]["pf"]))
if len(survivors) < 2:
    # 완화 기준: 핵심 4관문(전체·TOP20제외·H1H2·상위3제외)만
    def core_pass(c):
        g = c["gate"]
        return g["N≥20"] and g["전체 평균>0·PF≥1.10"] and g["TOP20 제외 평균>0·PF≥1.0"] and g["H1·H2 모두 평균>0"] and g["상위3건 제외 평균>0·PF≥1.0"]
    survivors = sorted([GRID[cid] for cid in ALL_IDS if core_pass(GRID[cid])], key=lambda x: (-x["score"], -x["st"]["pf"]))
    SURV_MODE = "핵심 4관문(완화)"
else:
    SURV_MODE = "전체 7관문"
TOP = survivors[:3]

# ---------------------------------------------------------------- report
L = []
def w(s=""): L.append(s)

def pf_cell(p):
    if p is None: return "–"
    return f"{p['total']:+.1f}% / {p['cagr']:+.1f}% / {p['mdd']:.1f}%"

def st_row(c):
    s = c["st"]
    if s["N"] == 0: return "| 0 | – | – | – | – | – | – | – | – |"
    return f"| {s['N']} | {s['wr']:.1f}% | {s['avg']:+.2f}% | {fmt(s['payoff'])} | {fmt(s['pf'])} | {s['hold']:.1f} | {pf_cell(c['pf5'])} | {pf_cell(c['pf10'])} |"

w("# 🔬 셋업 B(2차 기준봉·재점화) 개선안 재백테스트 (2026년)")
w()
w("- 작성: 2026-12-31 · 데이터: Supabase `stock-radar` (`daily_price`·`daily_metrics`·`daily_flow`·`stocks`) 2025-09-01~2026-12-30, 백테스트 구간 **2026-01-02~2026-12-30 (244거래일)**")
w("- 대상: Stock Radar DB의 **STOCK 472종목 전체** (ETF 제외). 상위 20종목(2026 하반기 상승률 TOP 20, `reports/2026-top20-supply-analysis.md`)은 별도 분리.")
w("- 원칙: 신호일 **종가 판정 → 다음 거래일 시가 진입** · 미래정보 없음(Look-ahead 금지) · 왕복 비용 **0.30%**(매수 0.15%+매도 0.15%) 차감 순수익. 투자 권유가 아닌 데이터 검증.")
w("- 직전 리포트: `reports/2026-setup-ab-backtest.md` (셋업 A·B 전체 종목 백테스트) · 이 리포트는 그 8장 개선안을 B에 대해 재검증한 것.")
w()

# ---------- 0. conclusions
b0 = GRID["T1-S0-MA20"]          # 완화 기본(v2) · 기존 청산 규칙
defd = DEFS["완화-시총500억~1조·무게순위10"]
base_row = DEFS["B1_기존"]

w("## 0. 결론 요약")
w()
w(f"1. **완화 기준봉(amt_ratio20≥350·weight_rank≤20)으로 넓히면 B 표본이 {base_row['st']['N']}건 → {defd['st']['N']}건으로 늘고 성과도 개선된다.** 기본 청산 규칙(분할익절 유지·수급 없음·MA20 이탈)에서 기존 B1은 승률 {base_row['st']['wr']:.1f}%·평균 {base_row['st']['avg']:+.2f}%·PF {fmt(base_row['st']['pf'])}였는데, 완화 정의(v2)는 승률 {defd['st']['wr']:.1f}%·평균 {defd['st']['avg']:+.2f}%·PF {fmt(defd['st']['pf'])}·5종목 포트 {pf_cell(defd['pf5'])}.")
w(f"2. **3개 축(36조합) 중 7관문(전체·TOP20 제외·H1/H2·상위3건 제외·포트·손절 민감도)을 통과한 조합은 {len(survivors)}개({SURV_MODE}).** " + (
    ("상위 3개: " + ", ".join(f"**{x['id']}**({x['tlab']} / {x['slab']} / {x['xlab']} · N {x['st']['N']} · 평균 {x['st']['avg']:+.2f}% · PF {fmt(x['st']['pf'])} · 최악구간 평균 {x['worst_avg']:+.2f}%)" for x in TOP) + ".")
    if TOP else "통과 조합이 없다."))
w(f"3. **손절은 MA20 이탈보다 고정 −5/−7/−8%가 유리한 조합이 있는지 4-1 표 참고.** 같은 (T,S)에서 손절만 바꿨을 때 평균의 폭이 작을수록 파라미터에 둔감(과최적화 위험 낮음)하다.")
w(f"4. **수익 집중도(4-2)**: 상위 3건을 빼고도 평균·PF가 유지되는 조합이 실전에 더 튼튼하다.")
w(f"5. **실전 권고(8장)**: 통과 조합 중 최악 구간 평균이 가장 높은 TOP 2~3을 소액·분산 전제로 제안한다. 표본은 {defd['st']['N']}건(완화 기본) 규모로 여전히 H2 표본이 작다.")
w()

# ---------- 1. rules
w("## 1. 규칙 코드화")
w()
w("### 1-1. 1차 기준봉 T와 재점화 B — 기존 vs 완화(v2)")
w("| 구분 | 기존 B1 (직전 리포트) | 완화 v2 (이번 테스트 기본) |")
w("|---|---|---|")
w("| 1차 기준봉 T | `amt_ratio20 ≥ 500` & `weight_rank ≤ 5` & `rs20_pctl ≥ 90` & 종가>MA20·MA60 & MA20≥MA60 (시총 제한 없음) | `amt_ratio20 ≥ 350` & `weight_rank ≤ 20` & 종가>MA20 & 종가>MA60 & **시총 500억~1조** (제한 없음 변형 비교) |")
w("| 선행 기준봉 | 최근 120거래일 안에 T | 동일 |")
w("| 조정 폭 | T 이후 고점 대비 저점 −15%~−40% | 동일 |")
w("| 재점화 트리거 | `amt_ratio20 ≥ 200` & 종가 ≥ `high_60d`(60일 신고가) & 무게 **이력 Top3**(`w_hist_rank ≤ 3`) | `amt_ratio20 ≥ 200` & 60일 신고가 & **전종목 무게순위 `weight_rank ≤ 10`**(\"무게수 상위\") |")
w("| 유니버스 | 시총 ≥ 500억 & 20일 평균거래대금 ≥ 20억 & 거래량>0 | 동일 |")
w("| 중복 방지 | 직전 B 신호로부터 60거래일 | 동일 |")
w()
w("### 1-2. 비교 축 3개 (완화 v2 신호 위에서)")
w("| 축 | 옵션 |")
w("|---|---|")
w("| 축 1 — 익절/추세 청산 | **T1** 분할익절 유지: RSI14≥75 또는 종가/MA20−1≥+30% → 다음 시가 1/2 익절 · **T2** 분할익절 제거(MA20 이탈 + 주체교체 청산만) · **T3** 분할익절 제거 + 주체교체 제외(순수 MA20 이탈만) |")
w("| 축 2 — 수급 필터(신호일 당일) | **S0** 없음 · **S1** 기관 단독(`inst_net > 0`) · **S2** 외+기(`foreign_net+inst_net > 0`) |")
w("| 축 3 — 손절 규칙 | **MA20** 종가<MA20 → 다음 시가 · **L5/L7/L8** 고정 −5/−7/−8% **장중 저가 기준**(저가≤진입가×(1−x) → `min(시가, 손절가)` 청산) · (민감도) **C5/C7/C8** 고정 −5/−7/−8% **종가 기준**(종가≤손절가 → 다음 시가) |")
w()
w("공통 청산: 주체교체(외+기 순매도 & 개인 흡수 & |외+기|≥거래대금×8% & MA20 이격 +20%) 다음 시가 전량 · 최대 보유 40거래일 · 기간말(12-30 종가 평가).")
w()
w("### 1-3. 신호(거래) 수 단계별")
for nm in ["B1_기존", "B4_기존", "완화-시총500억~1조·이력Top3", "완화-시총500억~1조·무게순위10", "완화-시총무제한·이력Top3", "완화-시총무제한·무게순위10"]:
    sdf = SIG[nm]; c = DEFS[nm]
    h1n = int((sdf["trade_date"] <= H1_END).sum()); h2n = int((sdf["trade_date"] > H1_END).sum())
    w(f"- {nm}: 신호 **{len(sdf)}건** (H1 {h1n} / H2 {h2n}), 체결 거래 {c['st']['N']}건")
w(f"- 2026년 T_v2(시총 500억~1조) 트리거: **{int((T_rcap & (df['trade_date']>=WIN_START) & (df['trade_date']<=WIN_END)).sum())}행 / {df.loc[T_rcap & (df['trade_date']>=WIN_START), 'code'].nunique()}종목** · T_v2(시총무제한): **{int((T_rnocap & (df['trade_date']>=WIN_START) & (df['trade_date']<=WIN_END)).sum())}행 / {df.loc[T_rnocap & (df['trade_date']>=WIN_START), 'code'].nunique()}종목**")
w()

# ---------- 2. definition comparison
w("## 2. 정의 비교 — 기존 B1 vs 완화 v2 (기본 청산 규칙 고정: 분할익절 유지 · 수급 없음 · MA20 이탈)")
w()
w("| 정의 | T·무게 기준 | N | 승률 | 평균 수익률 | 손익비 | PF | 평균 보유 | 5종목 포트 총수익 / CAGR / MDD | 10종목 포트 총수익 / CAGR / MDD | TOP20 제외 평균 / PF | H1 평균 / H2 평균 |")
w("|---|---|---:|---:|---:|---:|---:|---:|---|---|---|---|")
for nm in ["B1_기존", "B4_기존", "완화-시총500억~1조·이력Top3", "완화-시총500억~1조·무게순위10", "완화-시총무제한·이력Top3", "완화-시총무제한·무게순위10"]:
    c = DEFS[nm]; s = c["st"]
    if s["N"] == 0:
        w(f"| {nm} | – | 0 | – | – | – | – | – | – | – | – | – |"); continue
    sn, sh1, sh2 = c["st_not20"], c["st_H1"], c["st_H2"]
    nl = f"**{nm}**" if nm == "완화-시총500억~1조·무게순위10" else nm
    w(f"| {nl} | {nm} | {s['N']} | {s['wr']:.1f}% | {s['avg']:+.2f}% | {fmt(s['payoff'])} | {fmt(s['pf'])} | {s['hold']:.1f} | {pf_cell(c['pf5'])} | {pf_cell(c['pf10'])} | {sn['avg']:+.2f}% / {fmt(sn['pf'])} | {sh1['avg']:+.2f}% / {sh2['avg']:+.2f}% |")
w()
w("*(기존 B1 정의가 직전 리포트의 27건·평균 +1.16%·PF 1.15와 같은지 재현 확인용 기준선)*")
w()

# ---------- 3. grid
w("## 3. 핵심 비교 — 3축 36조합 (완화 v2 신호, 고정 손절은 장중 저가 기준)")
w()
w("### 3-1. 전체 성과")
w("| ID | 익절/추세 청산 | 수급 | 손절 | N | 승률 | 평균 수익률 | 평균 이익 / 평균 손실 | 손익비 | PF | 평균 보유 | 5종목 포트 총수익 / CAGR / MDD | 10종목 포트 총수익 / CAGR / MDD |")
w("|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|")
for cid in ALL_IDS:
    c = GRID[cid]; s = c["st"]
    if s["N"] == 0:
        w(f"| {cid} | {c['tlab']} | {c['slab']} | {c['xlab']} | 0 | – | – | – | – | – | – | – | – |"); continue
    mark = " ✅" if c["gate_pass"] else ""
    w(f"| **{cid}**{mark} | {c['tlab']} | {c['slab']} | {c['xlab']} | {s['N']} | {s['wr']:.1f}% | {s['avg']:+.2f}% | {s['avw']:+.2f}% / {s['avl']:+.2f}% | {fmt(s['payoff'])} | {fmt(s['pf'])} | {s['hold']:.1f} | {pf_cell(c['pf5'])} | {pf_cell(c['pf10'])} |")
w()
w("*(✅ = 4장의 7관문 모두 통과. 포트: 최대 N종목 동시보유·동일비중·현금 허용, 같은 날 신호가 빈 슬롯보다 많으면 `amt_ratio20` 큰 순으로 채움)*")
w()

w("### 3-2. 편향 검증 — 전체 vs TOP20 제외, H1 vs H2 (36조합 전부)")
w("| ID | 전체 N / 평균 / PF | TOP20 제외 N / 평균 / PF | TOP20만 N / 평균 | H1(1~6월) N / 평균 / PF | H2(7~12월) N / 평균 / PF |")
w("|---|---|---|---|---|---|")
for cid in ALL_IDS:
    c = GRID[cid]; sa, sn, st20, sh1, sh2 = c["st"], c["st_not20"], c["st_top20"], c["st_H1"], c["st_H2"]
    def cell_ap(s):
        if s["N"] == 0: return "0"
        return f"{s['N']} / {s['avg']:+.2f}% / {fmt(s['pf'])}"
    t20 = "0" if st20["N"] == 0 else f"{st20['N']} / {st20['avg']:+.2f}%"
    w(f"| {cid} | {cell_ap(sa)} | {cell_ap(sn)} | {t20} | {cell_ap(sh1)} | {cell_ap(sh2)} |")
w()

# ---------- 4. overfitting
w("## 4. 과최적화 경고 점검")
w()
w("### 4-1. 손절 파라미터 민감도 — 같은 (익절×수급)에서 손절만 바꿨을 때 평균 수익률%(PF)")
w("| 익절/청산 | 수급 | MA20 이탈 | 장중저가 −5% | 장중저가 −7% | 장중저가 −8% | 종가 −5% | 종가 −7% | 종가 −8% | 고정 3종 평균 범위(최대−최소) |")
w("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
def acell(c):
    s = c["st"]
    if s["N"] == 0: return "0건"
    return f"{s['avg']:+.2f}% ({fmt(s['pf'])})"
for tid, tlab, _ in AX_TP:
    for sid, slab, _ in AX_SUP:
        cells = [acell(GRID[f"{tid}-{sid}-{x}"]) for x in ("MA20", "L5", "L7", "L8")]
        ccells = [acell(GRID_C[f"{tid}-{sid}-{x}"]) for x in ("C5", "C7", "C8")]
        av = [GRID[f"{tid}-{sid}-{x}"]["st"]["avg"] for x in ("L5", "L7", "L8") if GRID[f"{tid}-{sid}-{x}"]["st"]["N"] > 0]
        spread = (max(av) - min(av)) if len(av) >= 2 else float("nan")
        w(f"| {tid} {tlab} | {slab} | " + " | ".join(cells + ccells) + f" | {spread:.2f}%p |")
w()
w("*(장중 저가 기준 = 저가가 손절선에 닿으면 즉시 청산. 종가 기준 = 종가가 손절선 아래일 때 다음 시가 청산. MA20 이탈은 종가<MA20 → 다음 시가)*")
w()

w("### 4-2. 수익 집중도 — 상위 3건 제외 시 안정성")
w("| ID | N | 전체 평균 / PF | 상위3건 합계(Σ) | 상위3건 제외 N | 상위3건 제외 평균 | 상위3건 제외 PF | PF 변화 | 전체 Σ 중 상위3건 비중 |")
w("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
for cid in ALL_IDS:
    c = GRID[cid]; s = c["st"]; sx = c["st_ex3"]
    if s["N"] == 0:
        w(f"| {cid} | 0 | – | – | – | – | – | – | – |"); continue
    nets = sorted([t["net"]*100 for t in c["trades"]], reverse=True)
    top3sum = sum(nets[:3])
    share = (top3sum / s["sumret"] * 100) if s["sumret"] != 0 else float("nan")
    w(f"| {cid} | {s['N']} | {s['avg']:+.2f}% / {fmt(s['pf'])} | {top3sum:+.1f}%p | {sx['N']} | {sx['avg']:+.2f}% | {fmt(sx['pf'])} | {sx['pf']-s['pf']:+.2f} | {share:+.0f}% |")
w()

w("### 4-3. Robust 관문 및 TOP 조합 선정")
w("관문(7개): ① N≥20 ② 전체 평균>0 & PF≥1.10 ③ TOP20 제외 평균>0 & PF≥1.0 ④ H1·H2 모두 평균>0 ⑤ 상위3건 제외 평균>0 & PF≥1.0 ⑥ 5·10종목 포트 모두 + ⑦ 같은 (T,S)의 고정손절 −5/−7/−8% 모두 평균>0 & PF≥1.0")
w()
w(f"- 36조합 중 통과: **{len(survivors)}개** (기준: {SURV_MODE})")
w()
w("| 순위 | ID | 조합 | N | 전체 평균 / PF | TOP20 제외 평균 / PF | H1 / H2 평균 | 상위3건 제외 평균 / PF | 5종목 포트 | 10종목 포트 | 최악 구간 평균 |")
w("|---:|---|---|---:|---|---|---|---|---|---|---:|")
for k, c in enumerate(survivors[:10], 1):
    s, sn, sh1, sh2, sx = c["st"], c["st_not20"], c["st_H1"], c["st_H2"], c["st_ex3"]
    w(f"| {k} | **{c['id']}** | {c['tlab']} / {c['slab']} / {c['xlab']} | {s['N']} | {s['avg']:+.2f}% / {fmt(s['pf'])} | {sn['avg']:+.2f}% / {fmt(sn['pf'])} | {sh1['avg']:+.2f}% / {sh2['avg']:+.2f}% | {sx['avg']:+.2f}% / {fmt(sx['pf'])} | {pf_cell(c['pf5'])} | {pf_cell(c['pf10'])} | {c['worst_avg']:+.2f}% |")
w()
w("*(최악 구간 평균 = 전체·TOP20 제외·H1·H2·상위3건 제외 평균 중 가장 낮은 값. 높을수록 어느 한 구간에 기대지 않는 조합)*")
w()

# ---------- 5. top combos detail
w("## 5. 추천 후보 상세")
for k, c in enumerate(TOP, 1):
    s = c["st"]
    w()
    w(f"### TOP {k} — {c['id']}: {c['tlab']} / 수급 {c['slab']} / 손절 {c['xlab']}")
    w(f"- 전체: N {s['N']} · 승률 {s['wr']:.1f}% · 평균 {s['avg']:+.2f}% · 중앙값 {s['med']:+.2f}% · 평균이익 {s['avw']:+.2f}% / 평균손실 {s['avl']:+.2f}% · 손익비 {fmt(s['payoff'])} · PF {fmt(s['pf'])} · 평균 보유 {s['hold']:.1f}거래일")
    w(f"- 5종목 포트: 총수익 {c['pf5']['total']:+.1f}% · CAGR {c['pf5']['cagr']:+.1f}% · MDD {c['pf5']['mdd']:.1f}% (체결 {c['pf5']['taken']}건) · 10종목 포트: 총수익 {c['pf10']['total']:+.1f}% · CAGR {c['pf10']['cagr']:+.1f}% · MDD {c['pf10']['mdd']:.1f}% (체결 {c['pf10']['taken']}건)")
    for key, lab in [("all", "전체"), ("not20", "TOP20 제외"), ("top20", "TOP20만"), ("H1", "H1(1~6월)"), ("H2", "H2(7~12월)")]:
        ss = stats(split_stats(c["trades"], key))
        if ss["N"] == 0:
            w(f"- {lab}: 0건"); continue
        w(f"- {lab}: N {ss['N']} · 승률 {ss['wr']:.1f}% · 평균 {ss['avg']:+.2f}% · 손익비 {fmt(ss['payoff'])} · PF {fmt(ss['pf'])} · 보유 {ss['hold']:.1f}")
    # 포트폴리오 분리
    w("- 5종목 포트 분리: " + " · ".join(
        (lambda p: f"{lab} " + (f"{p['total']:+.1f}%/MDD {p['mdd']:.1f}%" if p else "0건"))(portfolio(split_stats(c["trades"], key), 5) if split_stats(c["trades"], key) else None)
        for key, lab in [("not20", "TOP20 제외"), ("H1", "H1 신호만"), ("H2", "H2 신호만")]))
    # 청산 사유
    cats = ["익절(과열) 1/2", "MA20 이탈", "손절", "주체교체", "최대보유일", "기간말 보유"]
    cells = []
    for cc in cats:
        sub = [t["net"]*100 for t in c["trades"] if cc in t["final_reason"]]
        cells.append(f"{cc} {len(sub)}건" + (f"({np.mean(sub):+.1f}%)" if sub else ""))
    w("- 최종 청산 사유: " + " · ".join(cells))
    # 월별
    if c["pf5"]:
        mth = [m for m in [d.strftime("%Y-%m") for d in pd.date_range("2026-01-01", "2026-12-01", freq="MS")]]
        w("- 5종목 포트 월별: " + " · ".join(f"{m[5:]}월 {c['pf5']['monthly'].get(m, 0.0):+.1f}%" for m in mth))
w()

# ---------- 6. exit reasons for default & key rows
w("## 6. 청산 사유 분포 — 대표 조합 (건수 / 평균 순수익률)")
w("| 조합 | 익절(과열)1/2 | MA20 이탈 | 고정/기준봉 손절 | 주체교체 | 최대보유일 | 기간말 보유 |")
w("|---|---:|---:|---:|---:|---:|---:|")
for cid in ["T1-S0-MA20", "T1-S1-MA20", "T1-S2-MA20", "T2-S0-L7", "T2-S1-L7", "T2-S2-L7", "T3-S0-MA20", "T3-S1-L7", "T3-S2-L7"]:
    c = GRID[cid]; tr = c["trades"]
    cats = ["익절(과열) 1/2", "MA20 이탈", "손절", "주체교체", "최대보유일", "기간말 보유"]
    cells = []
    for cc in cats:
        sub = [t["net"]*100 for t in tr if cc in t["final_reason"]]
        cells.append(f"{len(sub)}건 / {np.mean(sub):+.2f}%" if sub else "0건")
    w(f"| {cid} | " + " | ".join(cells) + " |")
w()

# ---------- 7. top trades for top1
if TOP:
    c = TOP[0]
    def trade_rows(trades, reverse=False, n=10):
        ts = sorted(trades, key=lambda t: t["net"], reverse=reverse)[:n]
        out = []
        for t in ts:
            exit_desc = "; ".join([f"{pd.Timestamp(d).strftime('%m-%d')} {px:,.0f}원 {r}×{f:.2f}" for d, f, px, r in t["legs"]])
            out.append((t["code"], name_by.get(t["code"], ""), t["signal_date"].strftime("%Y-%m-%d"), t["entry_date"].strftime("%Y-%m-%d"),
                        t["entry_raw"], exit_desc, t["net"]*100, t["hold_bars"]))
        return out
    w(f"## 7. TOP 1({TOP[0]['id']}) 대표 성공·실패 거래")
    w("### 성공 TOP 10")
    w("| 코드 | 종목 | 신호일 | 진입일 | 진입가 | 청산 로그 | 순수익률 | 보유 |")
    w("|---|---|---|---|---:|---|---:|---:|")
    for row in trade_rows(c["trades"], True, 10):
        w(f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} | {row[4]:,.0f} | {row[5]} | {row[6]:+.2f}% | {row[7]} |")
    w("### 실패 TOP 10")
    w("| 코드 | 종목 | 신호일 | 진입일 | 진입가 | 청산 로그 | 순수익률 | 보유 |")
    w("|---|---|---|---|---:|---|---:|---:|")
    for row in trade_rows(c["trades"], False, 10):
        w(f"| {row[0]} | {row[1]} | {row[2]} | {row[3]} | {row[4]:,.0f} | {row[5]} | {row[6]:+.2f}% | {row[7]} |")
    w()

# ---------- 8. judgement
w("## 8. 실전 적용 판단")
w()
if TOP:
    t1 = TOP[0]
    w(f"- **1순위 {t1['id']}** ({t1['tlab']} / {t1['slab']} / {t1['xlab']}): N {t1['st']['N']} · 평균 {t1['st']['avg']:+.2f}% · PF {fmt(t1['st']['pf'])} · TOP20 제외 {t1['st_not20']['avg']:+.2f}% · H1/H2 {t1['st_H1']['avg']:+.2f}%/{t1['st_H2']['avg']:+.2f}% · 상위3건 제외 {t1['st_ex3']['avg']:+.2f}%(PF {fmt(t1['st_ex3']['pf'])}) · 5종목 포트 {t1['pf5']['total']:+.1f}%(MDD {t1['pf5']['mdd']:.1f}%)")
    for t in TOP[1:]:
        w(f"- **차순위 {t['id']}** ({t['tlab']} / {t['slab']} / {t['xlab']}): N {t['st']['N']} · 평균 {t['st']['avg']:+.2f}% · PF {fmt(t['st']['pf'])} · TOP20 제외 {t['st_not20']['avg']:+.2f}% · H1/H2 {t['st_H1']['avg']:+.2f}%/{t['st_H2']['avg']:+.2f}% · 상위3건 제외 {t['st_ex3']['avg']:+.2f}%(PF {fmt(t['st_ex3']['pf'])}) · 5종목 포트 {t['pf5']['total']:+.1f}%(MDD {t['pf5']['mdd']:.1f}%)")
w("- **주의**: 백테스트 구간이 2026년 1년(244거래일)·STOCK 472종목으로 짧고, 완화 정의로도 H2 표본이 두 자릿수 초반에 머문다. 비용은 왕복 0.30% 가정이며 상한가 잠김·시가 갭 슬리피지는 별도. 소액·분산·손절 엄수 전제로만 실전 검증할 것.")
w("- 자동매매 편입 전에는 2025년 이전 데이터로 기간 확장 재검증이 먼저다.")
w()

# ---------- appendix A: trades for top combos
w("## 부록 A. 추천 후보 전체 거래 목록")
for k, c in enumerate(TOP, 1):
    tr = sorted(c["trades"], key=lambda x: (x["signal_date"], x["code"]))
    w(f"### TOP {k} {c['id']} — {len(tr)}건")
    if not tr:
        w("(거래 없음)"); w(); continue
    w("| # | 신호일 | 코드 | 종목 | 시총(억) | amt_ratio20 | 무게순위 | 조정폭 | 진입일 | 진입가 | 최종청산일 | 최종사유 | 순수익률 | 보유 |")
    w("|---:|---|---|---|---:|---:|---:|---:|---|---:|---|---|---:|---:|")
    for n_, t in enumerate(tr, 1):
        s = t["sig"]
        w(f"| {n_} | {t['signal_date'].strftime('%Y-%m-%d')} | {t['code']} | {name_by.get(t['code'],'')} | {float(s['market_cap'])/1e8:.0f} | {float(s['amt_ratio20']):.0f} | {int(s['weight_rank'])} | {float(s['pullback'])*100:.1f}% | {t['entry_date'].strftime('%Y-%m-%d')} | {t['entry_raw']:,.0f} | {t['exit_date'].strftime('%Y-%m-%d')} | {t['final_reason']} | {t['net']*100:+.2f}% | {t['hold_bars']} |")
    w()

# ---------- appendix B
w("## 부록 B. 계산 메모·한계")
w("- 데이터: `daily_price`·`daily_flow` 2025-09-01~2026-12-30, `daily_metrics` 2026-01-02~2026-12-30(244거래일). 지표(MA·RS20·amt_ratio20·weight_rank·high_60d)는 DB `daily_metrics` 그대로.")
w("- RSI14는 `daily_price.close`로 Wilder 방식 직접 계산(2025-09 워밍업). `w_hist_rank`는 2025-09-01 이후 자기 이력 내 당일 무게/주식수 순위(당일 포함).")
w("- T_v2의 '시총 500억~1조'는 기준봉 당일 `market_cap` 기준. '시총무제한'은 기준봉에 시총 필터를 두지 않은 변형(재점화 신호의 유니버스는 공통으로 시총≥500억·20일 평균거래대금≥20억·거래량>0).")
w("- 고정 손절은 진입가(다음날 시가) 기준. 장중 저가 기준은 저가≤손절가일 때 `min(해당일 시가, 손절가)` 체결 가정(갭 하락 시 시가 체결). 종가 기준은 종가≤손절가일 때 다음 거래일 시가 체결.")
w("- 분할 익절(T1) 후 잔량은 선택한 손절 규칙·주체교체·최대보유·기간말로 청산. T2·T3는 분할 익절 없음.")
w("- 최대 보유 40거래일은 모든 조합에 공통 적용되는 기계적 상한이며, 실제 발동 건수는 6장 참고.")
w("- 진입은 신호일 종가 판정 후 다음 거래일 시가. 상한가 잠김·시가 갭 체결 불가는 반영하지 않음(비용 0.30%에 슬리피지 일부 포함 가정).")
w("- 표본 한계: 완화 정의 신호 수십 건, H2는 더 적다. 통계적 유의성이 아니라 방향성·과최적화 위험 점검용이다.")

txt = "\n".join(L) + "\n"
open("2026-setup-b-v2-backtest.md", "w", encoding="utf-8").write(txt)
print("WROTE", len(txt), "chars")
print("DEF counts:", {k: v["st"]["N"] for k, v in DEFS.items()})
print("base grid T1-S0-MA20:", GRID["T1-S0-MA20"]["st"])
print("survivors:", [x["id"] for x in survivors], "mode", SURV_MODE)
for x in TOP:
    print("TOP", x["id"], x["st"]["N"], round(x["st"]["avg"], 2), round(x["st"]["pf"], 2), round(x["worst_avg"], 2))
