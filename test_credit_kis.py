"""2026-12-15 bj 승인 시험(저장 없음): 한국투자증권 증시자금 종합으로 2019-01-02부터 받아 DB 저장값과 대조.
DB는 읽기만(토큰도 캐시만 읽음). 결과는 credit_kis_report.md."""
import os, datetime, psycopg2, kis_mktfunds
lines = []
def log(*a):
    s = " ".join(str(x) for x in a); print(s); lines.append(s)
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.set_session(readonly=True); cur = con.cursor()
cur.execute("select access_token from kis_token where key_name='default' and expires_at > now() + interval '20 minutes'")
row = cur.fetchone()
if not row:
    log("토큰 캐시가 없거나 곧 끝나서 시험을 못 함(새로 발급하지 않음)"); open("credit_kis_report.md", "w").write("\n".join(lines)); raise SystemExit(0)
open(os.environ.get("GITHUB_ENV", "/dev/null"), "a").write(f"KIS_ACCESS_TOKEN={row[0]}\n")
today = datetime.date.today()
mf = kis_mktfunds.fetch(row[0], datetime.date(2019, 1, 2), today, log=log)
log(f"# 한국투자증권 증시자금 종합 시험 ({datetime.datetime.utcnow():%Y-%m-%d %H:%M} UTC)")
log(f"- 받은 날: {len(mf)}일 ({min(mf)}~{max(mf)})" if mf else "- 받은 날 없음")
emp = {k: sum(1 for v in mf.values() if v[k] is None) for k in ("deposit", "credit", "unpaid")}
log(f"- 빈 값: 예탁금 {emp['deposit']}, 신용 {emp['credit']}, 미수금 {emp['unpaid']}")
# 해마다 거래일 수(빠진 날 확인)
by = {}
for d in mf: by[d.year] = by.get(d.year, 0) + 1
log("- 해마다 받은 날: " + ", ".join(f"{y} {n}" for y, n in sorted(by.items())))
# 1) 글로벌시황 저장값(신용 합계 조원, 미수금 억원)
cur.execute("select trade_date, symbol, close from global_series_daily where symbol in ('CR:CREDIT_TOTAL','CR:UNPAID')")
g = {}
for d, s, c in cur.fetchall(): g.setdefault(d, {})[s] = float(c) if c is not None else None
def cmp(name, pairs):
    both = [(d, a, b) for d, a, b in pairs if a is not None and b is not None]
    same = sum(1 for _, a, b in both if abs(a - b) <= max(0.5, abs(b) * 1e-4))
    diff = [(d, a, b) for d, a, b in both if abs(a - b) > max(0.5, abs(b) * 1e-4)]
    log(f"- {name}: 둘 다 있는 날 {len(both)} · 같음 {same} · 다름 {len(diff)}" + ("" if not diff else " · 예) " + "; ".join(f"{d} 받은값 {a:g} 저장값 {b:g}" for d, a, b in diff[:5])))
    return diff
log("## 글로벌시황 표(global_series_daily)와 대조")
cmp("신용융자 합계(억원)", [(d, mf[d]["credit"], (g[d].get("CR:CREDIT_TOTAL") or 0) * 1e4 if g[d].get("CR:CREDIT_TOTAL") is not None else None) for d in mf if d in g])
cmp("미수금(억원)", [(d, mf[d]["unpaid"], g[d].get("CR:UNPAID")) for d in mf if d in g])
gl = max((d for d in g if g[d].get("CR:CREDIT_TOTAL") is not None), default=None)
log(f"- 글로벌시황 저장 최신일 {gl} → 새로 채울 날 {sum(1 for d in mf if gl and d > gl)}일")
# 2) 시장 사계 표(season_money_daily, 억원)
cur.execute("select d, deposit, credit from season_money_daily")
s = {d: (float(a) if a is not None else None, float(b) if b is not None else None) for d, a, b in cur.fetchall()}
log("## 시장 사계 표(season_money_daily)와 대조")
cmp("투자자예탁금(억원)", [(d, mf[d]["deposit"], s[d][0]) for d in mf if d in s])
cmp("신용융자(억원)", [(d, mf[d]["credit"], s[d][1]) for d in mf if d in s])
log(f"- 사계 표에서 예탁금 빈 날 {sum(1 for v in s.values() if v[0] is None)} · 신용 빈 날 {sum(1 for v in s.values() if v[1] is None)} · 이 중 이번에 채울 수 있는 날 {sum(1 for d, v in s.items() if (v[0] is None or v[1] is None) and d in mf)}")
log("## 최근 5일 받은 값(억원)")
for d in sorted(mf)[-5:]:
    v = mf[d]; log(f"- {d} 예탁금 {v['deposit']:,.0f} · 신용 {v['credit']:,.0f} · 미수금 {v['unpaid']:,.0f}")
open("credit_kis_report.md", "w").write("\n".join(lines) + "\n")
