# -*- coding: utf-8 -*-
"""v_gap_open 이상값 원인 점검(읽기 전용). 결과: gap355.md"""
import os, psycopg2
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(); L = ["# gap 점검2"]
cur.execute("""select to_char(trade_date,'YYYY-MM') m, count(*) n, count(*) filter (where gap_pct=0) z, count(*) filter (where gap_pct<-20) neg, count(*) filter (where gap_pct>=3 and gap_pct<=30) pos3
 from public.v_gap_open group by 1 order by 1""")
L.append("월 / 행 / gap=0 / gap<-20 / gap 3~30"); [L.append(f"  {r}") for r in cur.fetchall()]
cur.execute("select code, trade_date::text, prev_close, open, high, close from public.v_gap_open where gap_pct<-20 order by random() limit 8")
L.append("gap<-20 샘플"); [L.append(f"  {r}") for r in cur.fetchall()]
cur.execute("select code, trade_date::text, prev_close, open, high, close from public.v_gap_open where gap_pct=0 and trade_date>'2026-11-01' order by random() limit 6")
L.append("gap=0 샘플(최근)"); [L.append(f"  {r}") for r in cur.fetchall()]
cur.execute("select count(*), count(*) filter (where open is null), count(*) filter (where open=close), count(*) filter (where open=0) from public.daily_price")
L.append(f"daily_price 총/open null/open=close/open=0: {cur.fetchone()}")
open("gap355.md", "w", encoding="utf-8").write("\n".join(L))
