# -*- coding: utf-8 -*-
"""오늘의 종목 스캔 표 캐시 갱신(2026-12-18) — 424_scan_today.sql 의 refresh_scan_daily() 실행(마감 후처리에서 하루 한 번)."""
import os, time, psycopg2
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor()
cur.execute("set statement_timeout='120s'")
cur.execute("select to_regprocedure('public.refresh_scan_daily()') is not null")
if not cur.fetchone()[0]:
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "424_scan_today.sql"), encoding="utf-8").read())
t0 = time.time()
cur.execute("select public.refresh_scan_daily()"); n = cur.fetchone()[0]; con.commit()
cur.execute("select max(trade_date), count(*) from scan_daily"); d, cnt = cur.fetchone()
print(f"scan_daily: {d} {cnt}행 (이번 갱신 {n}행, {time.time() - t0:.1f}초)", flush=True)
