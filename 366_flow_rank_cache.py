# -*- coding: utf-8 -*-
"""수급 순위 캐시 갱신(2026-12-11) — 366_flow_rank_cache.sql 의 refresh_flow_rank_daily() 실행.
장 마감 후처리(post_compute)에서 하루 한 번(16·18시 연쇄) 돌아, 화면이 매번 flow_rank_on 을 다시 계산하지 않게 함.
사용: SUPABASE_DB_URL=... python 366_flow_rank_cache.py
"""
import os, time, psycopg2

con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor()
cur.execute("set statement_timeout='120s'")
cur.execute("select to_regprocedure('public.refresh_flow_rank_day(date)') is not null")
if not cur.fetchone()[0]:
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "366_flow_rank_cache.sql"), encoding="utf-8").read())
t0 = time.time()
cur.execute("select public.refresh_flow_rank_daily()")
n = cur.fetchone()[0]
con.commit()
cur.execute("select trade_date, count(*), (select count(distinct trade_date) from flow_rank_daily) from flow_rank_daily group by 1 order by 1 desc limit 1")
d, cnt, days = cur.fetchone()
print(f"flow_rank_daily: {d} {cnt}행 · {days}거래일치 (이번 갱신 {n}행, {time.time() - t0:.1f}초)", flush=True)
