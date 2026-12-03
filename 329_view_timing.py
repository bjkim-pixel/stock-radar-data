# -*- coding: utf-8 -*-
"""공개 뷰 전체의 조회 시간(로그인 역할 authenticated, 제한 8초)을 ANALYZE 전/후로 재서 느린 뷰를 찾는다. 읽기 전용 + ANALYZE.
사용: SUPABASE_DB_URL=... python 329_view_timing.py [--report r.md]"""
import os, sys, time, psycopg2
ARGS = sys.argv[1:]
REPORT = ARGS[ARGS.index("--report") + 1] if "--report" in ARGS else "view_timing_report.md"
lines = []
def log(m): print(m, flush=True); lines.append(str(m))

def timing(con, views):
    res = {}
    cur = con.cursor()
    for v in views:
        t0 = time.time(); st = "ok"
        try:
            cur.execute("begin"); cur.execute("set local role authenticated"); cur.execute("set local statement_timeout='8s'")
            cur.execute(f'select * from public."{v}" limit 100000'); n = len(cur.fetchall())
        except Exception as e:
            st = "TIMEOUT" if "statement timeout" in str(e) else "ERR " + str(e).strip().splitlines()[0][:60]; n = 0
        cur.execute("rollback")
        res[v] = (time.time() - t0, st, n)
    return res

def main():
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True; cur = con.cursor()
    cur.execute("select viewname from pg_views where schemaname='public' and viewname like 'v\\_%' order by 1")
    views = [r[0] for r in cur.fetchall()]
    log(f"- 뷰 {len(views)}개"); before = timing(con, views)
    cur.execute("set statement_timeout='300s'"); t0 = time.time()
    for t in ("daily_price", "daily_flow"): cur.execute(f"analyze public.{t}")
    log(f"- ANALYZE daily_price, daily_flow {time.time()-t0:.1f}s")
    after = timing(con, views)
    log("\n| 뷰 | 전(s) | 후(s) | 상태(후) | 행 |\n|---|---|---|---|---|")
    for v in sorted(views, key=lambda x: -max(before[x][0], after[x][0])):
        b, a = before[v], after[v]
        if max(b[0], a[0]) >= 0.5 or a[1] != "ok" or b[1] != "ok":
            log(f"| {v} | {b[0]:.2f}{'' if b[1]=='ok' else ' '+b[1]} | {a[0]:.2f} | {a[1]} | {a[2]} |")
    log(f"\n- 0.5초 미만 정상: {sum(1 for v in views if max(before[v][0],after[v][0])<0.5 and after[v][1]=='ok' and before[v][1]=='ok')}개")

if __name__ == "__main__":
    try: main()
    finally: open(REPORT, "w", encoding="utf-8").write("\n".join(lines))
