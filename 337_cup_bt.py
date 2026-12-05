# -*- coding: utf-8 -*-
"""컵앤핸들(기준봉→가짜하락→회복→손잡이→재돌파) 백테스트 — 읽기 전용. 결과: cup_bt.md
데이터: daily_price(2025-09~) 일봉, v_stock_sector 업종, us_daily/us_master(미국 업종·테마 ETF), market_daily(KOSPI)
비용: 왕복 0.3% 차감. 진입 = 신호 다음날 시가(보수적) · 같은 종목 보유 중엔 신규 진입 없음."""
import os, math, statistics as st, psycopg2, psycopg2.extras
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
dates = sorted({x["t"] for v in D.values() for x in v}); DI = {t: i for i, t in enumerate(dates)}
# KOSPI 시장 필터
cur.execute("select trade_date::text t, index_close::float c from market_daily where market='KOSPI' and index_close is not null order by 1")
kp = cur.fetchall(); KPOK = {}
for i, r in enumerate(kp):
    w = [x["c"] for x in kp[max(0, i - 20):i]]
    KPOK[r["t"]] = len(w) >= 10 and r["c"] > sum(w) / len(w)
# 한국 업종 20일 수익률 순위(동일가중, 일별 수익률 평균 누적)
secret = defaultdict(dict)   # sector -> date -> 20d return(%)
byS = defaultdict(list)
for code, v in D.items():
    s = SEC.get(code)
    if s: byS[s].append(code)
daily = defaultdict(lambda: defaultdict(list))
for code, v in D.items():
    s = SEC.get(code)
    if not s: continue
    for k in range(1, len(v)):
        daily[s][v[k]["t"]].append(v[k]["c"] / v[k - 1]["c"] - 1)
for s, m in daily.items():
    idx = 1.0; ser = []
    for t in dates:
        x = m.get(t)
        if x and len(x) >= 2: idx *= 1 + sum(x) / len(x)
        ser.append(idx)
    for i, t in enumerate(dates):
        if i >= 20: secret[s][t] = (ser[i] / ser[i - 20] - 1) * 100
def krSecRank(t):
    xs = sorted([(secret[s].get(t), s) for s in secret if secret[s].get(t) is not None and len(byS[s]) >= 3], reverse=True)
    return {s: k + 1 for k, (_, s) in enumerate(xs)}, len(xs)
# 미국: 한국 업종 ↔ 미국 테마 ETF(있는 것만)
USMAP = {"보안": ["BUG", "CIBR", "HACK", "IHAK"], "반도체": ["SMH", "SOXX"], "방산": ["SHLD", "ITA", "XAR"], "전력/에너지": ["GRID", "NUKZ", "URA", "XLU"],
         "2차전지": ["LIT", "BATT"], "바이오": ["XBI", "IBB"], "IT/플랫폼": ["IGV", "XLK"], "금융": ["XLF"], "증권": ["IAI"], "기계": ["BOTZ", "HUMN"],
         "인프라": ["PAVE"], "자동차": ["CARZ"], "화학/소재": ["XLB"], "통신": ["XLC"], "소비재": ["XLY"], "엔터·미디어": ["XLC"], "화장품": ["XLP"], "조선/해운": ["SEA", "BOAT"]}
tick = sorted({x for v in USMAP.values() for x in v})
cur.execute("select code, trade_date::text t, close::float c from us_daily where code = any(%s) and close>0 order by code, trade_date", (tick,))
US = defaultdict(list)
for r in cur.fetchall(): US[r["code"]].append((r["t"], r["c"]))
P("미국 ETF 보유:", {k: len(v) for k, v in US.items()})
import bisect
def usR21(tk, t):   # t(한국 날짜) 이전 마지막 미국 거래일 기준 21거래일 수익률
    s = US.get(tk)
    if not s: return None
    ts = [x[0] for x in s]; j = bisect.bisect_left(ts, t) - 1
    if j < 21: return None
    return (s[j][1] / s[j - 21][1] - 1) * 100
cur.execute("select code, trade_date::text t, close::float c from us_daily where code in ('SPY','QQQ') order by 1,2")
BM = defaultdict(list)
for r in cur.fetchall(): BM[r["code"]].append((r["t"], r["c"]))
def bmR21(t):
    s = BM.get("SPY") or BM.get("QQQ")
    if not s: return 0
    ts = [x[0] for x in s]; j = bisect.bisect_left(ts, t) - 1
    return (s[j][1] / s[j - 21][1] - 1) * 100 if j >= 21 else 0
def usTheme(sec, t):   # 그 업종 대응 미국 ETF 1개월 수익률(가장 높은 것) - SPY 1개월
    v = [usR21(x, t) for x in USMAP.get(sec, [])]; v = [x for x in v if x is not None]
    return (max(v) - bmR21(t)) if v else None
COST = 0.3

def bars(v, i, o):
    x = v[i]
    if not (x["c"] > x["o"] > 0 and x["h"] > x["l"]): return False
    if x["w"] < o["wMin"] or x["a"] < o["amt"] * 1e8: return False
    if (x["c"] / x["o"] - 1) * 100 < o["body"] or (x["c"] - x["l"]) / (x["h"] - x["l"]) < 0.6: return False
    pv = v[max(0, i - 20):i]
    if len(pv) < 10: return False
    return x["a"] >= o["ax"] * (sum(y["a"] for y in pv) / len(pv))

def exitTrade(v, e, entry, o, stop0):
    """e = 진입일 index(시가 진입). 반환 (exit_idx, exit_px, why)"""
    stop = stop0; hi = entry; tp1 = False; part = 0.0; got = 0.0
    for k in range(e, min(len(v), e + o["hold"])):
        x = v[k]
        if x["o"] <= stop and k > e: return k, x["o"], "stop", part, got
        if x["l"] <= stop: return k, stop, "stop", part, got
        if o["ex"] == "tp":   # +tp1 절반 · +tp2 나머지, 1차 후 본전 스톱
            if not tp1 and x["h"] >= entry * (1 + o["tp1"] / 100):
                tp1 = True; part = 0.5; got = entry * (1 + o["tp1"] / 100); stop = max(stop, entry)
            if x["h"] >= entry * (1 + o["tp2"] / 100): return k, entry * (1 + o["tp2"] / 100), "tp2", part, got
        hi = max(hi, x["c"])
        if o["ex"] == "trail" and hi >= entry * 1.10 and x["c"] < hi * (1 - o["trail"] / 100): return k, x["c"], "trail", part, got
        if o["ex"] == "ma" and k - e >= 3:
            m = [y["c"] for y in v[k - 9:k + 1]]
            if len(m) == 10 and x["c"] < sum(m) / 10 and x["c"] > entry * 1.05: return k, x["c"], "ma10", part, got
        if o["ex"] == "low10" and k - e >= 5:
            lo = min(y["l"] for y in v[k - 10:k])
            if x["c"] < lo: return k, x["c"], "low10", part, got
    k = min(len(v), e + o["hold"]) - 1
    return k, v[k]["c"], "time" if k < len(v) - 1 else "open", part, got

def ret_of(entry, px, part, got):
    r = (1 - part) * (px / entry - 1) + part * (got / entry - 1) if part else px / entry - 1
    return r * 100 - COST

def signals(o):
    """각 종목에서 패턴 신호 날짜(k) 목록. 반환 [(code, k, info)]"""
    out = []
    for code, v in D.items():
        n = len(v); busyUntil = -1
        Bs = [i for i in range(n) if bars(v, i, o)]
        for i in Bs:
            R = v[i]["c"] if o["ref"] == "close" else v[i]["h"]
            phase = "dip"; minc = 1e18; jr = None; hh = 0; hl = 1e18
            for j in range(i + 1, min(n, i + o["cup"])):
                c = v[j]["c"]
                if phase == "dip":
                    minc = min(minc, c)
                    if c > R * (1 + o["brk"] / 100) and minc > R * (1 - o["dip"] / 100): break      # 눌림 없이 바로 위로 → 이 패턴 아님
                    if minc < R * (1 - o["dipMax"] / 100): break                                    # 너무 깊음
                    if minc <= R * (1 - o["dip"] / 100) and c >= R * (1 - o["near"] / 100):
                        phase = "handle" if o["handle"] else "brk"; jr = j; hh = v[j]["h"]; hl = v[j]["l"]
                        if not o["handle"]: hh = R
                        continue
                elif phase == "handle":
                    if j - jr >= o["hMin"] and c > max(hh, R) * (1 + o["brk"] / 100) and v[j]["w"] >= o["w2"] and v[j]["a"] >= o["a2"] * 1e8:
                        if j > busyUntil: out.append((code, j, {"B": v[i]["t"], "R": R, "dipPct": (minc / R - 1) * 100, "hl": hl}))
                        busyUntil = j + o["hold"]; break
                    if c < max(hh, R) * (1 - o["hDep"] / 100): phase = "dip"; minc = min(minc, c); continue   # 손잡이가 너무 깊으면 다시 컵으로
                    hh = max(hh, v[j]["h"]); hl = min(hl, v[j]["l"])
                    if j - jr > o["hMax"]: break
                else:   # 손잡이 없이 회복 돌파
                    if c > R * (1 + o["brk"] / 100) and v[j]["w"] >= o["w2"] and v[j]["a"] >= o["a2"] * 1e8:
                        if j > busyUntil: out.append((code, j, {"B": v[i]["t"], "R": R, "dipPct": (minc / R - 1) * 100, "hl": min(x["l"] for x in v[jr:j + 1])}))
                        busyUntil = j + o["hold"]; break
                    if c < R * (1 - o["dipMax"] / 100): break
    return out

def run(o, filt=None, label=""):
    sig = signals(o); res = []
    for code, k, inf in sig:
        v = D[code]
        if k + 1 >= len(v): continue
        t = v[k]["t"]; sec = SEC.get(code)
        if filt and not filt(code, t, sec, v, k): continue
        e = k + 1; entry = v[e]["o"]
        if entry > v[k]["c"] * (1 + o.get("gapMax", 8) / 100): continue   # 다음날 갭이 너무 크면 패스
        stop0 = entry * (1 - o["stop"] / 100)
        if o.get("stopHL"): stop0 = max(stop0, inf["hl"] * 0.98)
        xk, px, why, part, got = exitTrade(v, e, entry, o, stop0)
        res.append({"code": code, "t": t, "r": ret_of(entry, px, part, got), "d": xk - e + 1, "why": why, "B": inf["B"], "sec": sec})
    return res

def summ(res, label):
    if not res: P(f"{label}: 0건"); return
    r = [x["r"] for x in res]; w = sum(1 for x in r if x > 0)
    P(f"{label}: {len(r)}건 · 승률 {w/len(r)*100:.0f}% · 평균 {st.mean(r):+.1f}% · 중앙 {st.median(r):+.1f}% · 합 {sum(r):+.0f}% · 최악 {min(r):+.1f}% · 최고 {max(r):+.1f}% · 평균보유 {st.mean(x['d'] for x in res):.0f}일")

BASE = dict(wMin=0.3, amt=300, ax=3, body=7, ref="close", cup=60, dip=8, dipMax=35, near=5, handle=True, hMin=3, hMax=20, hDep=12, brk=0,
            w2=0.1, a2=200, stop=7, ex="trail", trail=15, tp1=15, tp2=30, hold=60)
P("# 컵앤핸들 백테스트", dates[0], "~", dates[-1], f"· {len(D)}종목 · 왕복비용 {COST}%")
P("BASE:", BASE)
# 0) 기준: 기준봉 다음날 바로 매수(패턴 없이)
def raw(o):
    res = []
    for code, v in D.items():
        busy = -1
        for i in range(len(v) - 1):
            if i <= busy or not bars(v, i, o): continue
            e = i + 1; entry = v[e]["o"]; xk, px, why, part, got = exitTrade(v, e, entry, o, entry * (1 - o["stop"] / 100))
            res.append({"code": code, "t": v[i]["t"], "r": ret_of(entry, px, part, got), "d": xk - e + 1, "why": why, "B": v[i]["t"], "sec": SEC.get(code)}); busy = xk
    return res
P("\n## 0. 비교 기준")
summ(raw(BASE), "기준봉 다음날 시가 매수(패턴 없음)")
P("\n## 1. 패턴 변형 (청산 = 고점 대비 15% 트레일링 · 손절 7% · 최대 60일)")
VAR = [("기본(손잡이 3~20일, 눌림 8%↑)", {}), ("손잡이 없음(회복 돌파)", {"handle": False}), ("눌림 5%↑", {"dip": 5}), ("눌림 12%↑", {"dip": 12}),
       ("기준가=기준봉 고가", {"ref": "high"}), ("재돌파 무게 0.2↑·거래대금 300억↑", {"w2": 0.2, "a2": 300}), ("재돌파 무게 조건 없음", {"w2": -9, "a2": 100}),
       ("기준봉 무게 0.5↑·500억↑", {"wMin": 0.5, "amt": 500}), ("기준봉 몸통 5%↑", {"body": 5}), ("컵 길이 40일", {"cup": 40})]
for nm, d in VAR: summ(run({**BASE, **d}), nm)
P("\n## 2. 청산 방식 (기본 패턴)")
for nm, d in [("15% 트레일링", {}), ("10% 트레일링", {"trail": 10}), ("익절 +15%/+30% 2분할", {"ex": "tp"}), ("10일선 이탈(+5% 이상일 때)", {"ex": "ma"}),
              ("10일 저점 이탈", {"ex": "low10"}), ("손절 5%", {"stop": 5}), ("손절 10%", {"stop": 10}), ("손절=손잡이 저점", {"stopHL": True, "stop": 12}), ("최대 보유 30일", {"hold": 30})]:
    summ(run({**BASE, **d}), nm)
P("\n## 3. 필터 (기본 패턴·청산)")
def fKP(code, t, sec, v, k): return KPOK.get(t, True)
def fSec(n):
    def f(code, t, sec, v, k):
        rk, m = krSecRank(t); return sec in rk and rk[sec] <= n
    return f
def fUS(th):
    def f(code, t, sec, v, k):
        x = usTheme(sec, t); return x is not None and x >= th
    return f
def fAmt(n):
    def f(code, t, sec, v, k): return v[k]["a"] >= n * 1e8
    return f
for nm, f in [("필터 없음", None), ("KOSPI > 20일선", fKP), ("한국 업종 20일 수익률 상위 5", fSec(5)), ("한국 업종 상위 3", fSec(3)),
              ("미국 대응 테마 1개월 > SPY+0%p", fUS(0)), ("미국 대응 테마 1개월 > SPY+5%p", fUS(5)), ("돌파일 거래대금 500억↑", fAmt(500)), ("돌파일 거래대금 1000억↑", fAmt(1000))]:
    summ(run(BASE, f), nm)
P("\n## 4. 조합")
def AND(*fs): return lambda *a: all(f(*a) for f in fs)
for nm, f in [("업종 상위5 + KOSPI", AND(fSec(5), fKP)), ("미국테마>SPY + KOSPI", AND(fUS(0), fKP)), ("업종 상위5 + 미국테마>SPY", AND(fSec(5), fUS(0))),
              ("업종5+미국+KOSPI", AND(fSec(5), fUS(0), fKP)), ("거래대금500 + 업종5", AND(fAmt(500), fSec(5)))]:
    summ(run(BASE, f), nm)
# 미국 테마가 한국 업종을 앞서는지: 한국 업종 이후 20일 수익률 vs 미국 대응 테마 1개월 초과수익
P("\n## 5. 미국 테마 선행성 — 매주 금요일 기준, 미국 대응 테마 1개월 초과수익 상·하위 업종의 이후 20일 한국 업종 수익률")
hi, lo = [], []
for i in range(25, len(dates) - 20, 5):
    t = dates[i]; t2 = dates[i + 20]; xs = []
    for s in secret:
        u = usTheme(s, t); a0 = secret[s].get(t2)
        if u is None or a0 is None or len(byS[s]) < 3: continue
        xs.append((u, a0, s))
    if len(xs) < 6: continue
    xs.sort(reverse=True); k = max(1, len(xs) // 3)
    hi += [x[1] for x in xs[:k]]; lo += [x[1] for x in xs[-k:]]
if hi: P(f"미국 강세 테마 상위 1/3 업종: 이후 20일 평균 {st.mean(hi):+.2f}% ({len(hi)}건) · 하위 1/3: {st.mean(lo):+.2f}% ({len(lo)}건)")
P("\n## 6. 거래 목록 (기본 + 업종 상위5 + KOSPI)")
res = run(BASE, AND(fSec(5), fKP))
for x in sorted(res, key=lambda z: z["t"]): P(f"{x['t']} {NM.get(x['code'],x['code'])}({x['sec']}) 기준봉 {x['B']} → {x['r']:+.1f}% {x['d']}일 {x['why']}")
P("\n## 7. 기본 패턴 전체 거래")
for x in sorted(run(BASE), key=lambda z: z["t"]): P(f"{x['t']} {NM.get(x['code'],x['code'])}({x['sec']}) 기준봉 {x['B']} → {x['r']:+.1f}% {x['d']}일 {x['why']}")
P("\n## 8. 사례 — 지니언스·안랩·엑스게이트 기준봉")
for code in ("263860", "053800", "356680"):
    v = D.get(code, [])
    P(NM.get(code), [(v[i]["t"], round(v[i]["w"], 2), round(v[i]["a"] / 1e8), round((v[i]["c"] / v[i]["o"] - 1) * 100, 1)) for i in range(len(v)) if v[i]["w"] >= 0.2 and v[i]["c"] > v[i]["o"]][-8:])
# 9) 모의 성과 요약
try:
    cur.execute("select * from paper_fills limit 1"); P("\npaper_fills cols:", list((cur.fetchone() or {}).keys()))
except Exception as e: con.rollback(); P("paper_fills", e)
open("cup_bt.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L[:80]))
