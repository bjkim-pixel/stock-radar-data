# -*- coding: utf-8 -*-
# 안랩(053800) 11/23~25 눌림목(기준봉 시가 회복) 후보 여부 — pullback.js 규칙 그대로(읽기 전용)
import os, psycopg2, datetime as dt
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); CODE = "053800"; O = ["# 안랩 눌림목 점검\n"]
c.execute("select name,security_type from stocks where code=%s", (CODE,)); O.append(f"- 종목: {c.fetchone()}")
c.execute("""select trade_date,open,high,low,close,volume,trade_amount,weight_per_share,market_cap from daily_price where code=%s and trade_date>='2025-09-01' order by trade_date""", (CODE,))
H = []
for d, o, h, l, cl, v, a, w, mc in c.fetchall():
    if d.weekday() >= 5: continue
    H.append(dict(d=str(d), o=float(o), h=float(h), l=float(l), c=float(cl), v=float(v or 0), a=float(a or 0), w=float(w or 0), mc=float(mc or 0)))
O.append(f"- 일봉 {len(H)}행, 마지막 {H[-1]['d']}\n")
def candles(hist):
    out = []
    for i, x in enumerate(hist):
        if not (x['o'] > 0 and x['c'] > x['o'] and x['h'] > x['l'] and x['w'] >= 0.5 and x['a'] >= 500e8): continue
        body = (x['c']-x['o'])/x['o']*100; pos = (x['c']-x['l'])/(x['h']-x['l'])*100
        if body < 10 or pos < 70: continue
        prev = hist[max(0, i-20):i]
        if len(prev) < 10: continue
        avg = sum(y['a'] for y in prev)/len(prev)
        if not x['a'] >= 4*avg: continue
        out.append(dict(i=i, d=x['d'], w=x['w'], o=x['o'], c=x['c'], a=x['a'], body=body, pos=pos))
    return out
O.append("## 기준봉 후보(전 기간, 양봉+10%·상단70%·무게≥0.5·500억·20일평균4배)")
for k in candles(H): O.append(f"- {k['d']} 시가 {k['o']:.0f} 종가 {k['c']:.0f} 몸통 {k['body']:.1f}% 위치 {k['pos']:.0f}% 무게 {k['w']:.2f} 거래대금 {k['a']/1e8:.0f}억")
for T in ("2026-11-23", "2026-11-24", "2026-11-25"):
    hist = [x for x in H if x['d'] < T]; m = len(hist); today = next((x for x in H if x['d'] == T), None)
    O.append(f"\n## {T} (t−1까지 {m}행, 당일 고{today['h']:.0f} 종{today['c']:.0f})" if today else f"\n## {T} 당일 행 없음")
    lv = sorted([k for k in candles(hist) if 2 <= m-k['i'] <= 63], key=lambda k: -k['w'])[:2]
    if not lv: O.append("- 관찰 기준봉 없음(최근 63거래일 내 기준봉 0개)"); continue
    for r, k in enumerate(lv, 1):
        seg = hist[k['i']:]; ref = k['c']; armed = False; dip = None; minc = 9e18
        for j in range(1, len(seg)):
            cl = seg[j]['c']; minc = min(minc, cl)
            if cl < ref:
                if not armed: dip = seg[j]['d']
                armed = True
            elif armed and cl >= ref*1.01: armed = False; dip = None
        gap = (today['c']/ref-1)*100 if today else None; gh = (today['h']/ref-1)*100 if today else None
        O.append(f"- {r}위 기준봉 {k['d']}(무게 {k['w']:.2f}) 기준가(종가) {ref:.0f} · 경과 {len(seg)}일 · 무장 {armed}(눌림 시작 {dip}) · 가장 깊은 종가 {(minc/ref-1)*100:.1f}% · 당일 종가 {gap:+.1f}%/고가 {gh:+.1f}% (돌파구간 +1~+6%)")
c.execute("select win,st,lead_nm,lead_trend from smx_state where code=%s and win in ('21','63')", (CODE,)); O.append(f"\n- 스마트머니(현재값, 과거 시점 값은 저장 안 됨): {c.fetchall()}")
c.execute("select trade_date,open,high,low,close from daily_price where code=%s and trade_date between '2026-11-16' and '2026-11-27' order by 1", (CODE,))
O.append("\n## 최근 일봉(시/고/저/종)"); [O.append(f"- {r[0]} {r[1]} {r[2]} {r[3]} {r[4]}") for r in c.fetchall()]
open("pb_ahnlab2.md", "w", encoding="utf-8").write("\n".join(O)); print("\n".join(O))
