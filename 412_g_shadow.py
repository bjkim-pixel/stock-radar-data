# -*- coding: utf-8 -*-
"""주도주 종가 진입 G 규칙 — 기록용 가상 추적(주문 없음, 2026-12-11 승인, 4주: 12-14 ~ 2027-01-08 수익일).
백테스트(작업 노트 bt_aug_dec)와 같은 계산을 DB 일봉으로 매번 처음부터 다시 해서 g_shadow 에 덮어씀.
- 신호(종가): 시총≥1000억, 거래대금≥10억, 상승률<29%, 20거래일 수익<+100% 중 주식무게수 상위 10
- 주식 쪽 하루 수익: 직전 5일 각 종가 묶음의 종목 평균 수익 합 / 5 − 0.25%/5
- 스위치: 시총≥1000억·거래대금≥10억(전날 기준) 동일가중 지수가 최근 20일 평균보다 위면 다음 날 주식, 아니면 KODEX 인버스(114800), 인버스로 바꾸는 날 0.1% 차감
사용: SUPABASE_DB_URL=... python 412_g_shadow.py [--check]  (--check: 8/3~12/11 백테스트 숫자 재현 출력)"""
import os, sys, json, datetime as dt, psycopg2
from collections import defaultdict

START, END = dt.date(2026, 12, 11), dt.date(2027, 1, 8)   # START = 첫 신호(종가), END = 마지막 수익일
CHECK = "--check" in sys.argv
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()

cur.execute("select trade_date, index_close from market_daily where market='KOSPI' and index_close is not null and trade_date >= '2026-06-01' order by 1")
days = cur.fetchall(); D = [d for d, _ in days]; kc = [float(c) for _, c in days]; ix = {d: i for i, d in enumerate(D)}; n = len(D)
cur.execute("select trade_date, close from etf_daily where code='114800' and close is not null and trade_date >= '2026-06-01'")
invc = {d: float(c) for d, c in cur.fetchall()}
# 2026-12-20: 주가 전체를 매번 받지 않고 바뀐 날짜만 받음(px_cache — Supabase 전송량 절감). 결과·순서는 원래 조회와 같음.
from px_cache import fetch_rows
_, _px = fetch_rows(cur, "g_shadow_price", """select p.trade_date, p.code, p.close, p.change_pct, p.weight_per_share, p.market_cap, p.trade_amount, s.name
  from daily_price p left join stocks s using(code)
  where p.trade_date >= '2026-06-01' and coalesce(p.is_partial,false)=false and p.close > 0""", sort_key=lambda r: (r[1], r[0]))   # 원래 order by p.code, p.trade_date
byc = defaultdict(list)
for d, code, close, chg, wps, cap, amt, name in _px:
    if d in ix: byc[code].append((ix[d], close, chg, wps, cap, amt, name))

ret = defaultdict(dict)        # ret[i][code]
elig = defaultdict(list)       # elig[i] = [(wps, code, name, chg)]
ewsum = defaultdict(float); ewcnt = defaultdict(int)
for code, rows in byc.items():
    for j, (i, close, chg, wps, cap, amt, name) in enumerate(rows):
        if j:
            pc = rows[j - 1][1]; r = close / pc - 1 if pc > 0 else 0
            r = r if abs(r) < 0.35 else 0
            ret[i][code] = r
            pi, _, _, _, pcap, pamt, _ = rows[j - 1]
            if pi == i - 1 and (pcap or 0) >= 1e11 and (pamt or 0) >= 1e9: ewsum[i] += r; ewcnt[i] += 1
        if j >= 20 and (cap or 0) >= 1e11 and (amt or 0) >= 1e9 and chg is not None and float(chg) < 29:
            c20 = rows[j - 20][1]
            if c20 > 0 and close / c20 - 1 < 1.0:
                elig[i].append((float(wps) if wps is not None else -1e9, code, name, float(chg)))
picks = {i: sorted(v, reverse=True)[:10] for i, v in elig.items()}
coh = {si: [c for _, c, _, _ in p] for si, p in picks.items()}

def raw_ret(t):
    s = 0.0
    for si in range(t - 5, t):
        m = coh.get(si)
        if not m: continue
        rs = [ret[t][c] for c in m if c in ret[t]]
        if rs: s += sum(rs) / len(rs)
    return s / 5 - 0.0025 / 5
ew = [ewsum[i] / ewcnt[i] if ewcnt[i] else 0.0 for i in range(n)]
ewl = [1.0]
for i in range(1, n): ewl.append(ewl[-1] * (1 + ew[i]))
def above(i):  # i 종가 기준 판단
    return True if i < 20 else ewl[i] > sum(ewl[i - 19:i + 1]) / 20
def kr(i): return kc[i] / kc[i - 1] - 1
def ir(i):
    a, b = invc.get(D[i]), invc.get(D[i - 1]); return a / b - 1 if a and b else 0.0
def run(a, b):
    out = []; prev_on = True
    for t in range(a, b + 1):
        on = above(t - 1); r = raw_ret(t) if on else ir(t) - (0.001 if prev_on else 0)
        prev_on = on; out.append((t, on, r))
    return out

if CHECK:
    for lab, a, b in [("8~10월", "2026-08-03", "2026-10-30"), ("11~12월", "2026-11-02", "2026-12-11")]:
        a, b = ix[dt.date.fromisoformat(a)], ix[dt.date.fromisoformat(b)]
        eq = 1; rq = 1
        for t, on, r in run(a, b): eq *= 1 + r; rq *= 1 + raw_ret(t)
        print(f"[재현] {lab}: 규칙 {100*(eq-1):+.1f}% · 스위치 없이 {100*(rq-1):+.1f}%")

s = ix.get(START)
if s is None: print("시작일 데이터 없음"); raise SystemExit
last = min(max(i for i in picks if i < n), ix.get(END, n - 1) if END in ix else n - 1)
rows = []; eq = keq = ieq = eeq = 1.0; prev_on = above(s - 1)
for i in range(s, last + 1):
    mode = None; r = rr = inr = kret = ewr = None
    if i > s:
        on = above(i - 1); rr = raw_ret(i); inr = ir(i)
        r = rr if on else inr - (0.001 if prev_on else 0); prev_on = on
        mode = "stock" if on else "inverse"; kret = kr(i); ewr = ew[i]
        eq *= 1 + r; keq *= 1 + kret; ieq *= 1 + inr; eeq *= 1 + ewr
    pk = [{"code": c, "name": nm, "wps": round(w, 4), "chg": round(ch, 2)} for w, c, nm, ch in picks.get(i, [])]
    nxt = ("stock" if above(i) else "inverse") if D[i] < END else None
    rows.append((D[i], mode, nxt, above(i), json.dumps(pk, ensure_ascii=False), rr, inr, r, eq, kret, keq, ieq, ewr, eeq))
cur.execute("delete from g_shadow where trade_date > %s", (D[last],))
for row in rows:
    cur.execute("""insert into g_shadow(trade_date, mode, next_mode, ew_above, picks, raw_ret, inv_ret, ret, eq, kospi_ret, kospi_eq, inv_eq, ew_ret, ew_eq, updated_at)
      values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()) on conflict (trade_date) do update set
      mode=excluded.mode, next_mode=excluded.next_mode, ew_above=excluded.ew_above, picks=excluded.picks, raw_ret=excluded.raw_ret,
      inv_ret=excluded.inv_ret, ret=excluded.ret, eq=excluded.eq, kospi_ret=excluded.kospi_ret, kospi_eq=excluded.kospi_eq,
      inv_eq=excluded.inv_eq, ew_ret=excluded.ew_ret, ew_eq=excluded.ew_eq, updated_at=now()""", row)
L = rows[-1]
lines = [f"G 기록용 추적 {START:%m/%d}~{D[last]:%m/%d} (종료 {END:%Y-%m-%d})",
         f"누적: 규칙 {100*(L[8]-1):+.2f}% · 코스피 {100*(L[10]-1):+.2f}% · 인버스만 {100*(L[11]-1):+.2f}% · 동일가중 {100*(L[13]-1):+.2f}%",
         f"{D[last]:%m/%d} 종가 판단: 다음 날 {'주식' if L[2]=='stock' else '인버스' if L[2]=='inverse' else '–(종료)'}",
         "선정 10종목: " + ", ".join(p["name"] or p["code"] for p in json.loads(L[4]))]
print("\n".join(lines)); open("g_shadow.md", "w").write("```\n" + "\n".join(lines) + "\n```\n")
