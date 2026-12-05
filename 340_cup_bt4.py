# -*- coding: utf-8 -*-
"""2차 백테스트(읽기 전용) — 기준봉 크기 등급 × 진입 시점 × 구조 손절. 결과: cup_bt2.md
진입: 신호 다음날 시가 · 왕복 0.3% · 같은 종목 겹치는 보유 없음 · 미래 정보 사용 없음"""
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


O = dict(win=40, dip=8, dipMax=40, near=3, cap=15, arm=10, trail=15, hold=60, w2=0.3, a2=300)
cur.execute("select trade_date::text t, score::float s from market_regime order by 1")
try: MR = {r["t"]: r["s"] for r in cur.fetchall()}
except Exception: MR = {}
PER = [("25-09~26-01", "2025-09-01", "2026-01-31"), ("26-02~26-05", "2026-02-01", "2026-05-31"), ("26-06~26-12", "2026-06-01", "2026-12-31")]
def per(res, a, b): return [x for x in res if a <= x[4] <= b]

O = dict(win=40, dip=8, dipMax=40, near=3, cap=15, arm=10, trail=15, hold=60, w2=0.3, a2=300)
cur.execute("select trade_date::text t, score::float s from market_regime order by 1")
MR = {r["t"]: r["s"] for r in cur.fetchall()}
PER = [("25-09~26-01", "2025-09-01", "2026-01-31"), ("26-02~26-05", "2026-02-01", "2026-05-31"), ("26-06~26-12", "2026-06-01", "2026-12-31")]
def per(res, a, b): return [x for x in res if a <= x[4] <= b]

P("# 4차 — 시장 상태 점수 필터의 기간별 안정성")
fM = lambda th: (lambda code, t, v, k: (MR.get(t) or 50) >= th)
P("시장 점수 보유 날짜:", len(MR), min(MR) if MR else None)
for nm, m, w, a, d in [("A 컵앤핸들 무게5", "cuph", 5, 1000, {}), ("B 가짜하락 매수 무게5", "dipbuy", 5, 1000, {}), ("C 컵앤핸들 무게3", "cuph", 3, 1000, {}), ("A 15:10 진입", "cuph", 5, 1000, {"atClose": True}), ("B 15:10 진입", "dipbuy", 5, 1000, {"atClose": True})]:
    for th in (40, 50):
        res = run(m, w, a, {**O, **d}, fM(th)); P(f"\n## {nm} · 점수 {th}↑"); summ(res, "전체")
        for pn, x, y in PER: summ(per(res, x, y), pn)
        top = sorted(res, key=lambda z: -z[0]); summ(top[3:], "상위 3건 제외"); summ(top[5:], "상위 5건 제외")
        for tr in (10, 20): summ(run(m, w, a, {**O, **d, "trail": tr}, fM(th)), f"트레일 {tr}%")
res = run("cuph", 5, 1000, O, fM(40)) + run("dipbuy", 5, 1000, O, fM(40))
P("\n## A+B 합(점수 40↑, 같은 종목 중복 허용)"); summ(res, "전체")
for pn, x, y in PER: summ(per(res, x, y), pn)
P("\n## 시장 점수 분포(기간별 평균)")
for pn, x, y in PER:
    v = [s for t, s in MR.items() if x <= t <= y]; P(pn, round(sum(v) / len(v), 1) if v else None, "· 40↑ 비율", round(sum(1 for z in v if z >= 40) / len(v) * 100) if v else None, "%")
P("\n## A·점수40↑ 거래")
for r in sorted(run("cuph", 5, 1000, O, fM(40)), key=lambda z: z[4]): P(f"{r[4]} {NM.get(r[3])}({SEC.get(r[3])}) 기준봉 {r[5]} → {r[0]:+.1f}% {r[1]}일 {r[2]} 점수 {MR.get(r[4])}")
P("\n## B·점수40↑ 거래")
for r in sorted(run("dipbuy", 5, 1000, O, fM(40)), key=lambda z: z[4]): P(f"{r[4]} {NM.get(r[3])}({SEC.get(r[3])}) 기준봉 {r[5]} → {r[0]:+.1f}% {r[1]}일 {r[2]} 점수 {MR.get(r[4])}")
open("cup_bt4.md", "w", encoding="utf-8").write("\n".join(L))
