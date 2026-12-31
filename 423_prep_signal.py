# -*- coding: utf-8 -*-
"""준비 신호(주식무게수 신기록, 시총 1000억~2조) 기록용 가상 추적 — 주문 없음. 2026-12-14 bj 승인(기록과 화면).
분석: 시총 2조 미만 종목의 주식무게수가 2025-09 이후 그 종목 최고를 새로 쓴 날, 다음 날 시가 진입 20거래일 수익이
     6/1~9/9 시장 대비 +6.2%p(48건), 9/10~11/12 +20.9%p(18건)였으나 업종 효과를 빼면 +7.1 / +9.3%p, 11/13 이후는 업종 대비 -10%p.
     그래서 4주(신호 12/15~2027-01-09) 기록으로 업종 대비 성과를 확인한다.
규칙(그날 종가까지 아는 값만):
  - 보통주(stocks.security_type='STOCK'), 시총 1000억 이상 2조 미만, 120거래일 이상 이력
  - 그날 주식무게수(weight_per_share) > 0 이고 2025-09-01 이후 그 종목의 이전 모든 날 최고보다 큼
  - 진입 = 다음 거래일 시가(가상). 결과 = 진입 후 5·10·20거래일 종가 / 진입가 − 1, 진행 중이면 최근 종가 기준
  - 시장 대비 = 같은 신호일 비교 대상(시총 1000억 이상·120일 이력 보통주) 같은 기간 수익 평균과의 차이
  - 업종 대비 = 같은 신호일 같은 업종(v_stock_sector) 다른 종목 3개 이상 평균과의 차이
  - 업종 동반 = 신호일 포함 최근 5거래일 안에 같은 업종 다른 종목(시총 1000억 이상)이 신기록을 낸 수
매 평일 20:50 한 번 2026-06-01 이후 전체를 다시 계산해 prep_signal 에 덮어씀(데이터 정정 반영). 자동매매 엔진과 무관.
사용: SUPABASE_DB_URL=... python 423_prep_signal.py [--dry] [--check]
  --dry   : DB에 쓰지 않고 계산 결과만 prep_signal.json·prep_signal.md 로 저장
  --check : 분석 숫자(6/1~9/9, 9/10~11/12, 11/13~) 재현 출력
"""
import os, sys, json, datetime as dt, psycopg2
from collections import defaultdict

HIST_FROM = dt.date(2025, 9, 1)          # 주식무게수 기록이 시작된 날
SIG_FROM = dt.date(2026, 6, 1)           # 기록할 신호의 시작
TRACK_FROM, TRACK_TO = dt.date(2026, 12, 15), dt.date(2027, 1, 9)   # 4주 추적 신호 구간
CAP_MIN, CAP_MAX = 1e11, 2e12
HZ = (5, 10, 20)
DRY, CHECK = "--dry" in sys.argv, "--check" in sys.argv

conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
cur.execute("set statement_timeout='10min'")

cur.execute("select trade_date from market_daily where market='KOSPI' and index_close is not null and trade_date >= %s order by 1", (HIST_FROM,))
D = [r[0] for r in cur.fetchall()]; ix = {d: i for i, d in enumerate(D)}; n = len(D)
# 2026-12-20: 주가 전체를 매번 받지 않고 바뀐 날짜만 받음(px_cache — Supabase 전송량 절감). 결과·순서는 원래 조회와 같음.
from px_cache import fetch_rows
_, _px = fetch_rows(cur, "prep_signal_price", """select p.code, p.trade_date, p.open, p.high, p.close, p.market_cap, coalesce(p.weight_per_share,0)
  from daily_price p join stocks s using(code)
  where s.security_type='STOCK' and p.trade_date >= %s and coalesce(p.is_partial,false)=false
    and p.close > 0 and p.open > 0""", (HIST_FROM,), sort_key=lambda r: (r[0], r[1]))   # 원래 order by p.code, p.trade_date
byc = defaultdict(list)
for code, d, o, h, c, cap, wps in _px:
    if d in ix: byc[code].append((ix[d], float(o), float(h or c), float(c), float(cap or 0), float(wps)))
from px_cache import fetch_static
_, _meta_rows = fetch_static(cur, "prep_stocks", "select s.code, s.name, vs.sector from stocks s left join v_stock_sector vs on vs.code=s.code where s.security_type='STOCK'")
meta = {code: (name, sec) for code, name, sec in _meta_rows}

# 1) 종목·날짜별 값: 신기록 여부, 진입가, 미래 종가
U = {}                       # (i, code) -> dict  (비교 대상 유니버스: 시총 1000억 이상, 120일 이력)
rec_by_day = defaultdict(set)   # i -> 그날 신기록 종목(시총 1000억 이상)
for code, rows in byc.items():
    prev_max = 0.0
    for j, (i, o, h, c, cap, wps) in enumerate(rows):
        prev = prev_max
        rec = wps > 0 and wps > prev
        prev_max = max(prev_max, wps)
        if j < 119 or cap < CAP_MIN: continue
        if rec: rec_by_day[i].add(code)
        if D[i] < SIG_FROM: continue
        nxt = rows[j + 1] if j + 1 < len(rows) else None
        fo = nxt[1] if nxt else None
        fut = {k: rows[j + k][3] for k in HZ if j + k < len(rows)}
        hh120 = max(r[2] for r in rows[j - 119:j + 1])
        ma20 = sum(r[3] for r in rows[j - 19:j + 1]) / 20; ma60 = sum(r[3] for r in rows[j - 59:j + 1]) / 60
        U[(i, code)] = dict(i=i, code=code, cap=cap, wps=wps, prev=prev,
                            rec=rec, fo=fo, entry_i=nxt[0] if nxt else None, fut=fut, last=rows[-1][3], held=len(rows) - 1 - j,
                            fromhi=c / hh120 - 1, aligned=(c > ma20 > ma60), sec=(meta.get(code) or (None, None))[1])

# 2) 같은 날 시장·업종 평균(각 기간별)
def ret(u, k):
    if not u["fo"]: return None
    if k == "now": return u["last"] / u["fo"] - 1
    return u["fut"][k] / u["fo"] - 1 if k in u["fut"] else None
avg = defaultdict(lambda: [0.0, 0])          # (i, k) -> 시장
savg = defaultdict(lambda: [0.0, 0])         # (i, sec, k) -> 업종
for u in U.values():
    for k in HZ + ("now",):
        r = ret(u, k)
        if r is None: continue
        a = avg[(u["i"], k)]; a[0] += r; a[1] += 1
        if u["sec"]:
            b = savg[(u["i"], u["sec"], k)]; b[0] += r; b[1] += 1

def ex(u, k):
    r = ret(u, k)
    if r is None: return None, None, None
    a = avg[(u["i"], k)]; m = r - a[0] / a[1]
    s = None
    if u["sec"]:
        b = savg[(u["i"], u["sec"], k)]
        if b[1] - 1 >= 3: s = r - (b[0] - r) / (b[1] - 1)
    return r, m, s

# 3) 신호 행
out = []
for (i, code), u in U.items():
    if not u["rec"] or u["cap"] >= CAP_MAX: continue
    comp = set()
    for t in range(max(0, i - 4), i + 1): comp |= rec_by_day.get(t, set())
    comp = {c for c in comp if c != code and (meta.get(c) or (None, None))[1] == u["sec"]} if u["sec"] else set()
    row = dict(signal_date=D[i].isoformat(), code=code, name=(meta.get(code) or ("", None))[0], sector=u["sec"],
               cap=round(u["cap"]), wps=u["wps"], prev_max_wps=u["prev"], sec_peers=len(comp),
               fromhi120=round(u["fromhi"], 4), aligned=bool(u["aligned"]),
               entry_date=D[u["entry_i"]].isoformat() if u["entry_i"] is not None else None,
               entry_open=u["fo"], days_held=u["held"] if u["fo"] else 0)
    for k in HZ + ("now",):
        r, m, s = ex(u, k)
        row[f"r_{k}"], row[f"exm_{k}"], row[f"exs_{k}"] = [None if v is None else round(v, 4) for v in (r, m, s)]
    out.append(row)
out.sort(key=lambda r: (r["signal_date"], r["code"]))

# 4) 요약
def summ(rows, k="20"):
    k = k if k == "now" else int(k)
    v = [r for r in rows if r[f"exm_{k}"] is not None]
    if not v: return "0건"
    em = [r[f"exm_{k}"] for r in v]; es = [r[f"exs_{k}"] for r in v if r[f"exs_{k}"] is not None]
    f = lambda a: f"{100 * sum(a) / len(a):+.1f}%p" if a else "–"
    w = lambda a: f"{100 * sum(x > 0 for x in a) / len(a):.0f}%" if a else "–"
    return f"{len(v)}건 · 시장 대비 {f(em)} (이긴 비율 {w(em)}) · 업종 대비 {f(es)} (이긴 비율 {w(es)})"
def between(a, b): return [r for r in out if a <= r["signal_date"] <= b]
lines = [f"# 준비 신호 기록 ({dt.datetime.now(dt.timezone(dt.timedelta(hours=9))):%Y-%m-%d %H:%M} KST)",
         f"- 데이터 마지막 날: {D[-1]} · 신호 {len(out)}건(6/1 이후)"]
if CHECK:
    lines += ["## 분석 숫자 재현 (20일, 진행 중은 최근 종가)",
              f"- 6/1~9/9: {summ(between('2026-06-01', '2026-09-09'))}",
              f"- 9/10~11/12: {summ(between('2026-09-10', '2026-11-12'))}",
              f"- 11/13~12/11 (최근 종가): {summ(between('2026-11-13', '2026-12-11'), 'now')}"]
tr = between(TRACK_FROM.isoformat(), TRACK_TO.isoformat())
def pp(v): return "–" if v is None else f"{100 * v:+.1f}%p"
lines += [f"## 4주 추적 ({TRACK_FROM} ~ {TRACK_TO} 신호)",
          f"- 지금까지(최근 종가): {summ(tr, 'now')}",
          f"- 업종 동반 1+: {summ([r for r in tr if r['sec_peers'] >= 1], 'now')}",
          f"- 단독: {summ([r for r in tr if r['sec_peers'] == 0], 'now')}",
          f"- 5일 결과: {summ(tr, '5')}", f"- 20일 결과: {summ(tr, '20')}",
          "## 최근 신호 10건"] + [
          f"- {r['signal_date']} {r['name']} [{r['sector'] or '–'}] 동반 {r['sec_peers']} · 지금 {100 * (r['r_now'] or 0):+.1f}% · "
          f"시장 대비 {pp(r['exm_now'])} · 업종 대비 {pp(r['exs_now'])}"
          for r in out[-10:][::-1]]
open("prep_signal.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("\n".join(lines))

if DRY:
    json.dump(out, open("prep_signal.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    raise SystemExit

# 5) 저장(표가 없으면 만들고, 전체 덮어쓰기)
cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "423_prep_signal.sql"), encoding="utf-8").read())
cols = list(out[0].keys()) if out else []
conn.autocommit = False
cur.execute("delete from public.prep_signal")
if out:
    ph = ",".join(["%s"] * len(cols))
    cur.executemany(f"insert into public.prep_signal({','.join(cols)}) values ({ph})", [tuple(r[c] for c in cols) for r in out])
conn.commit()
print(f"prep_signal {len(out)}행 저장")
