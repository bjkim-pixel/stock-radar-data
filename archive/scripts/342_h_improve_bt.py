# -*- coding: utf-8 -*-
"""342 H 보강 백테스트(읽기 전용) 결과: bt342.md"""
import os, bisect, statistics as st, psycopg2, psycopg2.extras
from collections import defaultdict
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L = []
def P(*a): L.append(" ".join(str(x) for x in a))
cur.execute("""select d.code, d.trade_date::text t, d.open::float o, d.high::float h, d.low::float l, d.close::float c,
                      coalesce(d.trade_amount,0)::float a, coalesce(d.weight_per_share,0)::float w, coalesce(d.market_cap,0)::float mc
               from daily_price d join stocks s on s.code=d.code
               where s.is_active and s.security_type='STOCK' and d.close>0 and coalesce(d.volume,0)>0 and extract(isodow from d.trade_date)<6
               order by d.code, d.trade_date""")
D = defaultdict(list)
for r in cur.fetchall(): D[r["code"]].append(r)
cur.execute("select code, sector from v_stock_sector"); SEC = {r["code"]: r["sector"] for r in cur.fetchall()}
cur.execute("select code, name from stocks"); NM = {r["code"]: r["name"] for r in cur.fetchall()}
cur.execute("select trade_date::text t, index_close::float c from market_daily where market='KOSPI' and index_close is not null order by 1")
kp = cur.fetchall(); KPOK = {}
for i, r in enumerate(kp):
    w = [x["c"] for x in kp[max(0, i - 20):i]]; KPOK[r["t"]] = len(w) >= 10 and r["c"] > sum(w) / len(w)
USMAP = {"보안": ["BUG"], "반도체": ["SMH", "SOXX"], "방산": ["SHLD"], "전력/에너지": ["NUKZ", "XLU"], "2차전지": ["LIT"], "IT/플랫폼": ["IGV", "XLK"],
         "금융": ["XLF"], "증권": ["XLF"], "기계": ["HUMN"], "화학/소재": ["XLB"], "통신": ["XLC"], "소비재": ["XLY"], "엔터·미디어": ["XLC"], "화장품": ["XLP"], "조선/해운": ["BOAT"]}
tick = sorted({x for v in USMAP.values() for x in v} | {"SPY"})
cur.execute("select code, trade_date::text t, close::float c from us_daily where code = any(%s) and close>0 order by code, trade_date", (tick,))
US = defaultdict(list)
for r in cur.fetchall(): US[r["code"]].append((r["t"], r["c"]))
def r21(tk, t):
    s = US.get(tk)
    if not s: return None
    ts = [x[0] for x in s]; j = bisect.bisect_left(ts, t) - 1
    return (s[j][1] / s[j - 21][1] - 1) * 100 if j >= 21 else None
def usEx(sec, t):
    v = [r21(x, t) for x in USMAP.get(sec, [])]; v = [x for x in v if x is not None]; b = r21("SPY", t) or 0
    return (max(v) - b) if v else None
COST = 0.3

def isB(v, i, wMin, amt, body=5):
    x = v[i]
    if not (x["c"] > x["o"] > 0 and x["h"] > x["l"] and x["w"] >= wMin and x["a"] >= amt * 1e8): return False
    if (x["c"] / x["o"] - 1) * 100 < body or (x["c"] - x["l"]) / (x["h"] - x["l"]) < 0.5: return False
    pv = v[max(0, i - 20):i]
    return len(pv) >= 10 and x["a"] >= 2.5 * sum(y["a"] for y in pv) / len(pv)

def trade(v, e, stop, o):
    entry0 = o.get("_entry")
    """다음날 시가 진입 e. 청산: 손절(장중) · +arm% 이후 고점 대비 trail% 종가 이탈 · 최대 hold일. 반환 (ret%, days, why)"""
    entry = entry0 if entry0 else v[e]["o"]; hi = entry
    if stop >= entry: return None
    for k in range(e, min(len(v), e + o["hold"])):
        x = v[k]
        if k > e and x["o"] <= stop: return ((x["o"] / entry - 1) * 100 - COST, k - e + 1, "stop")
        if x["l"] <= stop: return ((stop / entry - 1) * 100 - COST, k - e + 1, "stop")
        hi = max(hi, x["c"])
        if hi >= entry * (1 + o["arm"] / 100) and x["c"] < hi * (1 - o["trail"] / 100): return ((x["c"] / entry - 1) * 100 - COST, k - e + 1, "trail")
    k = min(len(v), e + o["hold"]) - 1
    return ((v[k]["c"] / entry - 1) * 100 - COST, k - e + 1, "time" if k < len(v) - 1 else "open")

def summ(res, label):
    if not res: P(f"- {label}: 0건"); return
    r = [x[0] for x in res]; w = sum(1 for x in r if x > 0); g = sum(x for x in r if x > 0); l_ = -sum(x for x in r if x < 0)
    P(f"- {label}: {len(r)}건 · 승률 {w/len(r)*100:.0f}% · 평균 {st.mean(r):+.1f}% · 중앙 {st.median(r):+.1f}% · 손익비(PF) {g/l_ if l_ else 99:.2f} · 최악 {min(r):+.1f}% · 최고 {max(r):+.1f}% · 보유 {st.mean(x[1] for x in res):.0f}일")

def run(mode, wMin, amt, o, filt=None, want=False):
    out = []
    for code, v in D.items():
        n = len(v); busy = -1; i = 0
        while i < n - 1:
            if not isB(v, i, wMin, amt): i += 1; continue
            R = v[i]["c"]; Ro = v[i]["o"]; sig = None; stop = None
            if mode == "next":                      # 기준봉 다음날
                sig = i; stop = max(Ro * 0.98, v[i + 1]["o"] * (1 - o["cap"] / 100)) if i + 1 < n else None
            else:
                minc = 1e18; dipped = False
                for j in range(i + 1, min(n - 1, i + o["win"])):
                    c = v[j]["c"]; minc = min(minc, v[j]["l"])
                    if minc < R * (1 - o["dipMax"] / 100): break
                    if c <= R * (1 - o["dip"] / 100): dipped = True
                    if mode == "dipbuy" and dipped and v[j]["w"] > 0 and c > v[j]["o"] and c <= R * (1 - o["dip"] / 100):   # 가짜하락 중 매수 유입 양봉
                        sig = j; stop = minc * 0.95; break
                    if mode == "reclaim" and dipped and c >= R * (1 - o["near"] / 100):                                        # 기준가 근처 회복
                        sig = j; stop = minc * 0.98; break
                    if mode == "reignite" and j - i >= 2 and isB(v, j, o.get("w2", wMin), o.get("a2", amt), body=3) and v[j]["c"] <= R * 1.35:   # 다시 강한 기준봉
                        sig = j; stop = max(v[j]["o"] * 0.98, v[j]["c"] * (1 - o["cap"] / 100)); break
                    if mode == "cuph" and dipped and c > R and v[j]["w"] >= o["w2"] and v[j]["a"] >= o["a2"] * 1e8:            # 회복 + 무게 재돌파
                        sig = j; stop = max(minc * 0.98, v[j + 1]["o"] * (1 - o["cap"] / 100)); break
            if sig is not None and sig + 1 < n and sig > busy:
                e = sig + 1; entry = v[e]["o"]
                oo = {**o, "_entry": v[sig]["c"]} if o.get("atClose") else o
                if o.get("atClose"): entry = v[sig]["c"]
                if stop is not None:
                    stop = max(stop, entry * (1 - o["cap"] / 100))
                    t = v[sig]["t"]
                    if (filt is None or filt(code, t, v, sig)) and entry <= v[sig]["c"] * 1.08:
                        r = trade(v, e, stop, oo)
                        if r: out.append(r + (code, t, v[i]["t"])); busy = e + r[1]
            i = max(i + 1, sig + 1 if sig is not None else i + 1)
    return out

def trade2(v, e, stop, o):
    """trade + 부분익절(half: +h% 도달 시 절반 매도 후 나머지 트레일)"""
    if not o.get("half"): return trade_orig(v, e, stop, o)
    entry = o["_entry"] if o.get("_entry") else v[e]["o"]; hi = entry
    if stop >= entry: return None
    h = o["half"]; got = None
    for k in range(e, min(len(v), e + o["hold"])):
        x = v[k]
        if k > e and x["o"] <= stop: px = x["o"]
        elif x["l"] <= stop: px = stop
        else: px = None
        if px is not None:
            r = (px / entry - 1) * 100 - COST
            return ((r + got) / 2 if got is not None else r, k - e + 1, "stop")
        if got is None and x["h"] >= entry * (1 + h / 100): got = h - COST
        hi = max(hi, x["c"])
        if hi >= entry * (1 + o["arm"] / 100) and x["c"] < hi * (1 - o["trail"] / 100):
            r = (x["c"] / entry - 1) * 100 - COST
            return ((r + got) / 2 if got is not None else r, k - e + 1, "trail")
    k = min(len(v), e + o["hold"]) - 1; r = (v[k]["c"] / entry - 1) * 100 - COST
    return ((r + got) / 2 if got is not None else r, k - e + 1, "time")
trade_orig = trade
def run2(o, filt=None):
    global trade
    trade = trade2
    try: return run("cuph", 5, 1000, {**o, "atClose": True}, filt)
    finally: trade = trade_orig

O = dict(win=40, dip=8, dipMax=40, near=3, cap=15, arm=10, trail=10, hold=60, w2=0.3, a2=300)
cur.execute("select trade_date::text t, score::float s from market_regime order by 1")
MR = {r["t"]: r["s"] for r in cur.fetchall()}
PER = [("25-09~26-01", "2025-09-01", "2026-01-31"), ("26-02~26-05", "2026-02-01", "2026-05-31"), ("26-06~26-12", "2026-06-01", "2026-12-31")]
def per(res, a, b): return [x for x in res if a <= x[4] <= b]
def full(res, label):
    summ(res, label)
    P("   " + " | ".join(f"{pn}: {len(per(res,x,y))}건 평균 {st.mean([z[0] for z in per(res,x,y)]):+.1f}%" if per(res,x,y) else f"{pn}: 0건" for pn, x, y in PER))
    top = sorted(res, key=lambda z: -z[0])
    if len(top) > 5:
        r = [z[0] for z in top[5:]]; g = sum(x for x in r if x > 0); l_ = -sum(x for x in r if x < 0); P(f"   상위5 제외 PF {g/l_ if l_ else 99:.2f}")
fM = lambda th: (lambda code, t, v, k: (MR.get(t) or 50) >= th)
fMK = lambda th: (lambda code, t, v, k: (MR.get(t) or 50) >= th and KPOK.get(t, True))
P("# 342 H 보강 — 15:10 진입·무게5·1000억 · 기본: 트레일 10 / 손절 15 / 눌림 8~40")
P("\n## 1. 시장 필터")
for th in (30, 40, 45, 50, 55, 60): full(run2(O, fM(th)), f"점수 {th}↑")
for th in (40, 45, 50): full(run2(O, fMK(th)), f"점수 {th}↑ + KOSPI>20일선")
P("\n## 2. 청산 (점수 40↑)")
for nm, d in [("arm10/trail10(기준)", {}), ("arm10/trail8", {"trail": 8}), ("arm10/trail12", {"trail": 12}), ("arm15/trail10", {"arm": 15}), ("arm5/trail8", {"arm": 5, "trail": 8}),
              ("절반 +10% 익절 후 트레일10", {"half": 10}), ("절반 +15% 익절", {"half": 15}), ("절반 +20% 익절", {"half": 20}), ("절반 +15% + 트레일12", {"half": 15, "trail": 12}),
              ("손절한도 10", {"cap": 10}), ("손절한도 12", {"cap": 12}), ("보유 40일", {"hold": 40}), ("보유 90일", {"hold": 90})]:
    full(run2({**O, **d}, fM(40)), nm)
P("\n## 4. 눌림 깊이 (점수 40↑)")
for dp in (5, 8, 12):
    for dm in (30, 40, 50): full(run2({**O, "dip": dp, "dipMax": dm}, fM(40)), f"눌림 {dp}%↑ ~ {dm}%↓")
for w in (20, 30, 40, 60): full(run2({**O, "win": w}, fM(40)), f"기준봉 후 {w}일 이내")
P("\n## 재돌파 조건 (점수 40↑)")
for w2, a2 in [(0.2, 200), (0.3, 300), (0.5, 300), (0.3, 500), (0.5, 500), (0.8, 500)]: full(run2({**O, "w2": w2, "a2": a2}, fM(40)), f"오늘 무게 {w2}↑ · {a2}억↑")
open("bt342.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L[:80]))
