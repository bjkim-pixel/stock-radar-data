# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31, egress 원인 파악용): pg_stat_statements가 있으면
반환 행이 많은 SQL 상위 30개(호출 수·총 행·평균 행·총 시간)를 _probe_egress.md로 남긴다.
없으면 확장 목록과 함께 안내만 남긴다. 쓰기·삭제 없음."""
import os, psycopg2

out = []
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.set_session(readonly=True, autocommit=True)
cur = c.cursor()

cur.execute("select extname from pg_extension order by 1")
exts = [r[0] for r in cur.fetchall()]
out.append("## extensions\n- " + ", ".join(exts))

def try_stat():
    cur.execute("select to_regclass('public.pg_stat_statements') is not null or to_regclass('pg_catalog.pg_stat_statements') is not null")
    if not cur.fetchone()[0]:
        cur.execute("select to_regprocedure('pg_stat_statements_reset()') is not null")
        if not cur.fetchone()[0]:
            out.append("\npg_stat_statements 없음 — 사용 불가")
            return
    try:
        cur.execute("""select calls, rows, round(rows::numeric/nullif(calls,0),1) avg_rows,
                              round(total_exec_time::numeric,0) tot_ms, round(total_exec_time/nullif(calls,0),1) avg_ms,
                              left(regexp_replace(query, '\\s+', ' ', 'g'), 220) q
                       from pg_stat_statements where dbid=(select oid from pg_database where datname=current_database())
                       order by rows desc limit 40""")
        out.append("\n## pg_stat_statements — 반환 행 상위 40 (calls / rows / avg_rows / tot_ms / avg_ms / query)")
        for calls, rows, avg_rows, tot, avg, q in cur.fetchall():
            out.append(f"- {calls} calls · {rows} rows · avg {avg_rows} · {tot}ms (avg {avg}ms) — {q}")
        cur.execute("""select calls, rows, round(total_exec_time::numeric,0) tot_ms, left(regexp_replace(query, '\\s+', ' ', 'g'), 200)
                       from pg_stat_statements where dbid=(select oid from pg_database where datname=current_database())
                       order by total_exec_time desc limit 20""")
        out.append("\n## 실행 시간 상위 20 (calls / rows / tot_ms / query)")
        for calls, rows, tot, q in cur.fetchall():
            out.append(f"- {calls} calls · {rows} rows · {tot}ms — {q}")
    except Exception as e:
        out.append(f"\npg_stat_statements 조회 실패: {type(e).__name__}: {e}")

try_stat()

# 오늘 하루 각 스크립트가 건드린 행 수 추정용: 최근 갱신 시각이 있는 표 (무거운 쓰기 확인)
cur.execute("""select relname, n_live_tup, n_dead_tup, last_autoanalyze
  from pg_stat_user_tables where n_live_tup > 50000 order by n_live_tup desc limit 20""")
out.append("\n## 큰 표 행 수")
for r in cur.fetchall():
    out.append("- " + " | ".join(str(x) for x in r))

open("_probe_egress.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
