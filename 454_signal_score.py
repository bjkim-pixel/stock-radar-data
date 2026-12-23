# -*- coding: utf-8 -*-
"""신호 화면 "최근 성적" 갱신(2026-12-23) — 454_signal_score.sql 의 refresh_signal_score() 실행(마감 후처리에서 하루 한 번)."""
import os, time, psycopg2
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor()
cur.execute("set statement_timeout='300s'")
cur.execute("select to_regclass('public.signal_score') is not null and exists (select 1 from information_schema.columns where table_name='signal_score' and column_name='win_all')")
if not cur.fetchone()[0]:
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "454_signal_score.sql"), encoding="utf-8").read())
t0 = time.time()
cur.execute("select public.refresh_signal_score()"); n = cur.fetchone()[0]; con.commit()
cur.execute("select key, per, n, days, d_from, d_to, ex, ex_med, win, win_all, as_of from signal_score order by key, per")
for r in cur.fetchall(): print(*r)
print(f"signal_score {n}행, {time.time() - t0:.1f}초", flush=True)
