# -*- coding: utf-8 -*-
"""v_gap_open 값 분포 점검(읽기 전용). 결과: gap354.md"""
import os, psycopg2
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(); L = ["# gap 분포"]
cur.execute("select now()::date, current_date")
L.append(f"DB 날짜: {cur.fetchone()}")
cur.execute("select min(gap_pct), max(gap_pct), avg(gap_pct), percentile_cont(0.5) within group (order by gap_pct), percentile_cont(0.99) within group (order by gap_pct), count(*) filter (where gap_pct>=1), count(*) filter (where gap_pct>=2), count(*) filter (where gap_pct>=5), count(*) filter (where gap_pct=0) from public.v_gap_open")
L.append(f"min/max/avg/중앙/99% / ≥1 ≥2 ≥5 / =0 : {cur.fetchone()}")
cur.execute("select code, trade_date::text, prev_close, open, close, gap_pct, change_pct from public.v_gap_open order by gap_pct desc limit 8")
L.append("상위 갭 8"); [L.append(f"  {r}") for r in cur.fetchall()]
cur.execute("select code, trade_date::text, prev_close, open, high, close, change_pct from public.v_gap_open where code='005930' order by trade_date desc limit 6")
L.append("삼성전자 최근"); [L.append(f"  {r}") for r in cur.fetchall()]
open("gap354.md", "w", encoding="utf-8").write("\n".join(L))
