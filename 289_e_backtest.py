# -*- coding: utf-8 -*-
"""전략 E(매물대 공백 돌파) 백테스트 1~2단계 — 읽기 전용.
 1) 과거 날짜별 '위쪽 개인 매물대' 재계산(05_metrics overhead_high 와 같은 정의:
    현재가~그날까지 최고 종가를 24등분, 구간별 개인 순매수 합 중 양수만 합산). 트리거 전날 값만 계산해 계산량을 줄임.
 2) 사건 연구: 일봉 기준 트리거(거래대금 급증 + 평소 변동폭 대비 큰 상승 + 전일 고가 돌파)가 난 날 종가에 샀다고 보고
    A 전략 매도 규칙(손절 5% · 익절 5분할 +3/6/9/12/15% · 손절 올리기)으로 청산, 최대 40거래일.
    체결강도는 과거 일별 자료가 없어 빠짐(장중 실전에서만 적용).
 비교: 매물대 가벼움(시총 대비 비율·금액 구간) vs 무거움 · 금융/지주 vs 그 외 · 유동성 하한별.
사용: SUPABASE_DB_URL=... python 289_e_backtest.py [--report e_bt.md]"""
import os, sys, math, statistics as st, collections, psycopg2, psycopg2.extras
REP = sys.argv[sys.argv.index("--report") + 1] if "--report" in sys.argv else "e_bt.md"
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
c.execute("select code,name,security_type,sector_krx as sector from stocks")
META = {r["code"]: r for r in c.fetchall()}
c.execute("""select p.code,p.trade_date d,p.open::float o,p.high::float h,p.low::float l,p.close::float cl,
                    coalesce(p.trade_amount,0)::float amt, coalesce(p.market_cap,0)::float cap, coalesce(f.individual_net,0)::float ind
             from daily_price p join stocks s on s.code=p.code and s.security_type='STOCK'
             left join daily_flow f on f.code=p.code and f.trade_date=p.trade_date
             where p.close>0 order by p.code,p.trade_date""")
S = collections.defaultdict(list)
for r in c.fetchall(): S[r["code"]].append(r)
import re
PREF = re.compile(r"우[A-C]?$|\d우[A-C]?\(|우선주")
FINRE = re.compile(r"금융|은행|보험|증권|지주|홀딩스|캐피탈|투자")
def is_fin(code):
    m = META.get(code) or {}
    return bool(FINRE.search((m.get("sector") or "") + " " + (m.get("name") or "")))

def overhead(rows, t):
    """rows[0..t] 기준 t일 위쪽 개인 매물대(원)"""
    lo = rows[t]["cl"]; hi = lo * UP   # 2026-12-02: 현재가 ~ 현재가×1.5 구간(사용자 정의)
    b = [0.0] * 24; w = (hi - lo) / 24
    for x in rows[:t + 1]:
        if lo < x["cl"] <= hi:
            i = min(23, max(0, int((x["cl"] - lo) / w)))
            b[i] += x["ind"]
    return sum(v for v in b if v > 0)

UP = 1.5
STOP = 5.0; FLOOR = 0.35; MAXD = 40
VARS = {"V1 A 규칙(익절 3~15%)": dict(steps=[3, 6, 9, 12, 15], ratchet="step"),
        "V2 목표 30%(익절 6~30%)": dict(steps=[6, 12, 18, 24, 30], ratchet="step"),
        "V3 익절 없이 고점 −10% 추적": dict(steps=[], trail=10),
        "V4 목표 30% · 손절은 본전까지만": dict(steps=[6, 12, 18, 24, 30], ratchet="be"),
        "V5 손절 5%만 · 40일 보유": dict(steps=[])}
def simulate(rows, t, steps=(3, 6, 9, 12, 15), ratchet="step", trail=None):
    """t일 종가 매수 → 청산. 반환: (수익률%, 보유일, 사유)"""
    STEPS = list(steps); n = len(STEPS); q = 1.0 / n if n else 0
    e = rows[t]["cl"]; left = 1.0; pnl = 0.0; filled = 0; peak = 0.0
    stop = e * (1 - STOP / 100)
    for k in range(1, MAXD + 1):
        if t + k >= len(rows): break
        x = rows[t + k]
        if x["o"] <= stop: return (pnl + left * (x["o"] / e - 1) * 100, k, "손절(갭)" if filled == 0 else "익절후 스톱")
        if x["l"] <= stop: return (pnl + left * (stop / e - 1) * 100, k, "손절" if filled == 0 else "익절후 스톱")   # 같은 날 고가·저가 순서는 모름 → 손절 먼저(보수적)
        for i in range(filled, n):
            tp = e * (1 + STEPS[i] / 100)
            if x["h"] >= tp: pnl += q * STEPS[i]; left -= q; filled = i + 1
        if left <= 1e-9: return (pnl, k, "익절 완료")
        peak = max(peak, (x["h"] / e - 1) * 100)
        # 손절 올리기(ratchet.js): 0.5R~1R 선형 → 본전+0.35%, 단계 체결 시 직전 단계 익절가
        R = STOP; base = -STOP
        if ratchet == "step":
            if peak >= R: base = FLOOR
            elif peak > 0.5 * R: base = -STOP + (FLOOR + STOP) * (peak - 0.5 * R) / (0.5 * R)
            if filled >= 1: base = max(base, FLOOR if filled == 1 else STEPS[filled - 2])
        elif ratchet == "be" and filled >= 1: base = FLOOR
        stop = max(stop, e * (1 + base / 100))
        if trail: stop = max(stop, e * (1 + peak / 100) * (1 - trail / 100))
    k = min(MAXD, len(rows) - 1 - t)
    if k <= 0: return None
    return (pnl + left * (rows[t + k]["cl"] / e - 1) * 100, k, "기간 만료" if k == MAXD else "진행 중")

def fwd(rows, t, n):
    return (rows[t + n]["cl"] / rows[t]["cl"] - 1) * 100 if t + n < len(rows) else None

EV = []
for code, rows in S.items():
    nm = (META.get(code) or {}).get("name") or ""
    if PREF.search(nm) or len(rows) < 61: continue
    for t in range(60, len(rows)):
        p = rows[t - 20:t]
        a20 = sum(x["amt"] for x in p) / 20
        if a20 <= 0: continue
        vol = sum(abs(p[i]["cl"] / (rows[t - 21 + i]["cl"]) - 1) for i in range(20)) / 20 * 100
        chg = (rows[t]["cl"] / rows[t - 1]["cl"] - 1) * 100
        if not (rows[t]["amt"] >= 3 * a20 and chg >= max(3.0, 1.5 * vol) and rows[t]["cl"] > rows[t - 1]["h"] and chg < 29.5): continue
        oh = overhead(rows, t - 1); cap = rows[t - 1]["cap"]
        r = simulate(rows, t)
        if r is None: continue
        vr = {k: simulate(rows, t, **v) for k, v in VARS.items()}
        EV.append(dict(code=code, name=nm, d=str(rows[t]["d"]), chg=chg, vol=vol, a20=a20 / 1e8, oh=oh / 1e8, ratio=(oh / cap * 100) if cap > 0 else None,
                       fin=is_fin(code), vr=vr, ret=r[0], days=r[1], why=r[2], f5=fwd(rows, t, 5), f10=fwd(rows, t, 10), f20=fwd(rows, t, 20), f40=fwd(rows, t, 40)))

def summ(L):
    if not L: return "| 0 | – | – | – | – | – | – | – |"
    R = [x["ret"] for x in L]; w = [x for x in R if x > 0]; ls = [x for x in R if x <= 0]
    pf = (sum(w) / -sum(ls)) if ls and sum(ls) < 0 else float("inf")
    def avg(k):
        v = [x[k] for x in L if x[k] is not None]; return f"{st.mean(v):+.1f}" if v else "–"
    return f"| {len(L)} | {len(w) / len(L) * 100:.0f}% | {st.mean(R):+.2f}% | {st.median(R):+.2f}% | {pf:.2f} | {avg('f5')} | {avg('f20')} | {avg('f40')} |"
HD = "| 그룹 | 건수 | 승률 | 평균 | 중앙값 | 손익비(PF) | 5일 | 20일 | 40일 |\n|---|---|---|---|---|---|---|---|---|"
def row(lbl, L): return f"| {lbl} " + summ(L)

out = [f"# 전략 E 백테스트 (매물대 공백 돌파)\n", f"- 종목 {len(S)}개 · 트리거 {len(EV)}건 · 기간 {min(e['d'] for e in EV) if EV else '–'} ~ {max(e['d'] for e in EV) if EV else '–'}",
       "- 트리거(일봉): 거래대금 ≥ 20일 평균×3 · 등락률 ≥ max(3%, 평소 변동폭×1.5) · 종가 > 전일 고가 · 상한가 제외",
       "- 매수 = 트리거 날 종가 · 청산 = A 규칙(손절 5%, 익절 +3/6/9/12/15% 각 20%, 손절 올리기), 최대 40거래일 · 수익률은 수수료·세금 제외",
       "- 위쪽 매물대 = 트리거 전날 기준 (전날 종가 ~ ×1.5 구간을 24등분, 구간별 개인 순매수 합 중 양수만)\n"]
liq = [x for x in EV if x["a20"] >= 20]
for lab, base in [("전체(유동성 무관)", EV), ("20일 평균 거래대금 ≥ 20억", liq)]:
    out.append(f"\n## {lab}\n" + HD)
    out.append(row("모든 트리거", base))
    out.append(row("매물대 0 (전고점 위·신고가권)", [x for x in base if x["oh"] <= 0]))
    for a, b in [(0, 0.5), (0.5, 1), (1, 3), (3, 1e9)]:
        out.append(row(f"시총 대비 매물대 {a}~{b if b < 1e9 else '∞'}%", [x for x in base if x["ratio"] is not None and x["oh"] > 0 and a <= x["ratio"] < b]))
    for a, b in [(0, 50), (50, 200), (200, 1e9)]:
        out.append(row(f"매물대 금액 {a}~{b if b < 1e9 else '∞'}억", [x for x in base if a <= x["oh"] < b]))
    light = [x for x in base if x["ratio"] is not None and x["ratio"] < 1]
    out.append(row("가벼움(<1%) · 금융/지주", [x for x in light if x["fin"]]))
    out.append(row("가벼움(<1%) · 그 외", [x for x in light if not x["fin"]]))
for th in (0, 10, 20, 50):
    L = [x for x in EV if x["a20"] >= th and x["ratio"] is not None and x["ratio"] < 1]
    out.append(f"\n- 가벼움(<1%) · 유동성 ≥ {th}억: " + summ(L))
ex = collections.Counter(x["why"] for x in EV if x["ratio"] is not None and x["ratio"] < 1)
out.append("\n## 가벼움(<1%) 청산 사유\n" + " · ".join(f"{k} {v}" for k, v in ex.most_common()))
def vsum(L, k):
    R = [x["vr"][k][0] for x in L if x["vr"][k]]
    if not R: return "| 0 | – | – | – | – | – |"
    w = [v for v in R if v > 0]; ls = [v for v in R if v <= 0]; pf = (sum(w) / -sum(ls)) if ls and sum(ls) < 0 else float("inf")
    dd = st.mean([x["vr"][k][1] for x in L if x["vr"][k]])
    return f"| {len(R)} | {len(w) / len(R) * 100:.0f}% | {st.mean(R):+.2f}% | {st.median(R):+.2f}% | {pf:.2f} | {dd:.1f}일 |"
G = {"매물대 0~50억(금융·지주 제외)": [x for x in EV if x["oh"] < 50 and not x["fin"]],
     "매물대 0 (금융·지주 제외)": [x for x in EV if x["oh"] <= 0 and not x["fin"]],
     "매물대 200억↑(비교)": [x for x in EV if x["oh"] >= 200 and not x["fin"]],
     "모든 트리거(비교)": EV}
for g, L in G.items():
    out.append(f"\n## 3단계 매도 규칙 비교 — {g}\n| 규칙 | 건수 | 승률 | 평균 | 중앙값 | PF | 평균 보유 |\n|---|---|---|---|---|---|---|")
    out += [f"| {k} " + vsum(L, k) for k in VARS]
for half, (a, b) in {"앞 6개월": ("0000", "2026-06-01"), "뒤 6개월": ("2026-06-01", "9999")}.items():
    L = [x for x in G["매물대 0~50억(금융·지주 제외)"] if a <= x["d"] < b]
    out.append(f"\n### 기간 나눔 — {half} (매물대 0~50억, 금융·지주 제외)\n| 규칙 | 건수 | 승률 | 평균 | 중앙값 | PF | 평균 보유 |\n|---|---|---|---|---|---|---|")
    out += [f"| {k} " + vsum(L, k) for k in VARS]
sam = [x for x in EV if x["code"] == "437730"]
out.append("\n## 삼현(437730) 트리거\n" + ("\n".join(f"- {x['d']} 등락 {x['chg']:+.1f}% 매물대 {x['oh']:.0f}억({x['ratio'] and round(x['ratio'], 2)}%) → A {x['ret']:+.1f}% · V2 {x['vr']['V2 목표 30%(익절 6~30%)'][0]:+.1f}% · V3 {x['vr']['V3 익절 없이 고점 −10% 추적'][0]:+.1f}% · 20일 {x['f20'] and round(x['f20'], 1)}% · 40일 {x['f40'] and round(x['f40'], 1)}%" for x in sam) or "- 트리거 없음(조건 미달)"))
best = sorted([x for x in EV if x["ratio"] is not None and x["ratio"] < 1], key=lambda x: -(x["f40"] or -999))[:15]
out.append("\n## 가벼움(<1%) 40일 상위 15\n| 날짜 | 종목 | 등락 | 매물대(억) | 비율 | 전략 수익 | 40일 |\n|---|---|---|---|---|---|---|")
out += [f"| {x['d']} | {x['name']} | {x['chg']:+.1f}% | {x['oh']:.0f} | {x['ratio']:.2f}% | {x['ret']:+.1f}% | {x['f40']:+.1f}% |" for x in best]
open(REP, "w").write("\n".join(out) + "\n")
print("\n".join(out[:40]))
