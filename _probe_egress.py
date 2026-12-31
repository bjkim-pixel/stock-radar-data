# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31, egress 원인 파악용). 쓰기·삭제 없음."""
import os, psycopg2

out = []
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.set_session(readonly=True, autocommit=True)
cur = c.cursor()
S = "extensions.pg_stat_statements"

try:
    cur.execute(f"select stats_reset, dealloc from extensions.pg_stat_statements_info")
    out.append("stats_reset / dealloc: " + str(cur.fetchall()))
except Exception as e:
    out.append("info 실패: " + str(e))

cur.execute(f"""select count(*) calls, sum(rows) rows, round(sum(total_exec_time)::numeric,0) ms
  from {S} where dbid=(select oid from pg_database where datname=current_database())""")
out.append("전체 합계 calls/rows/ms: " + str(cur.fetchall()))

cur.execute(f"""select count(*) calls, sum(rows) rows from {S}
  where query ilike '%pgrst_source%' and dbid=(select oid from pg_database where datname=current_database())""")
out.append("PGRST 계열 calls/rows: " + str(cur.fetchall()));

for title, where, order in (
    ("호출 수 상위 40 (전체)", "true", "calls desc"),
    ("PGRST(웹·릴레이) 반환 행 상위 20", "query ilike '%pgrst_source%'", "rows desc"),
):
    cur.execute(f"""select calls, rows, round(rows::numeric/nullif(calls,0),1) avg_rows,
                           round(total_exec_time::numeric,0) tot_ms, left(regexp_replace(query,'\\s+',' ','g'), 190) q
                    from {S} where dbid=(select oid from pg_database where datname=current_database()) and {where}
                    order by {order} limit {40 if '40' in title else 20}""")
    out.append("\n## " + title)
    for calls, rows, avg, tot, q in cur.fetchall():
        out.append(f"- {calls} calls · {rows} rows · avg {avg} · {tot}ms — {q}")

open("_probe_egress.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
