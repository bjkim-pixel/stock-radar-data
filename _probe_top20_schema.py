# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31): TOP20 수급·매집 분석용 스키마·커버리지 확인."""
import os, psycopg2
CODES = ["263860","053800","051630","150900","468530","042510","092870","010640","170790","067920",
         "950200","489460","340450","052460","086040","134580","051160","054920","129920","290270"]
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
def add(s): out.append(str(s))
for t in ["daily_price","daily_flow","daily_program","daily_metrics","stocks","stock_overview","v_stock_sector","v_stock_flow_periods","v_stock_chart","record_wt_top","gap_open","prep_signal"]:
    cur.execute("""select column_name, data_type from information_schema.columns where table_schema='public' and table_name=%s order by ordinal_position""",(t,))
    cols = cur.fetchall()
    add(f"## {t} ({len(cols)} cols): " + ", ".join(f"{a}:{b}" for a,b in cols))
# coverage per date-bearing table for the 20 codes
for t in ["daily_price","daily_flow","daily_program","daily_metrics","gap_open"]:
    cur.execute(f"select count(*), min(trade_date)::text, max(trade_date)::text, count(distinct code) from public.{t} where code = any(%s)", (CODES,))
    add(f"cov {t}: rows,min,max,codes = {cur.fetchone()}")
    cur.execute(f"select max(trade_date)::text, min(trade_date)::text from public.{t} where code=%s", (CODES[0],))
    add(f"  {CODES[0]} in {t}: {cur.fetchone()}")
# per-stock coverage
for t in ["daily_price","daily_flow","daily_program","daily_metrics"]:
    cur.execute(f"select code, count(*), min(trade_date)::text, max(trade_date)::text from public.{t} where code = any(%s) group by code order by code", (CODES,))
    add(f"per {t}: " + "; ".join(f"{a}:{b}({c1}~{d})" for a,b,c1,d in cur.fetchall()))
# distinct sources/partials
cur.execute("select source, is_partial, count(*) from daily_flow where code = any(%s) group by 1,2", (CODES,))
add("daily_flow source/partial: " + str(cur.fetchall()))
cur.execute("select source, is_partial, count(*) from daily_price where code = any(%s) group by 1,2", (CODES,))
add("daily_price source/partial: " + str(cur.fetchall()))
# overall table date ranges
for t in ["daily_price","daily_flow","daily_program","daily_metrics","gap_open"]:
    cur.execute(f"select min(trade_date)::text, max(trade_date)::text, count(*) from public.{t}")
    add(f"all {t}: {cur.fetchone()}")
# stocks info
cur.execute("""select s.code,s.name,s.market,s.security_type,s.sector_krx,s.sector_kis,s.sector_kis_lcls,s.listed_shares,s.is_active,s.first_seen,s.last_seen
from stocks s where s.code = any(%s) order by s.code""",(CODES,))
for r in cur.fetchall(): add("stock " + str(r))
cur.execute("""select * from stock_overview where code = any(%s)""",(CODES,))
for r in cur.fetchall(): add("ov " + str(r)[:600])
cur.execute("""select * from v_stock_sector where code = any(%s)""",(CODES,))
for r in cur.fetchall(): add("sec " + str(r))
# function/view defs for record_wt_top existence
cur.execute("select table_name from information_schema.tables where table_schema='public' and (table_name like '%record%' or table_name like '%wt%' or table_name like '%gap%')")
add("tables: " + str([x[0] for x in cur.fetchall()]))
cur.execute("select routine_name from information_schema.routines where routine_schema='public' and (routine_name like '%record%' or routine_name like '%prep%')")
add("routines: " + str([x[0] for x in cur.fetchall()]))
open("_probe_top20_schema.md","w",encoding="utf-8").write("\n".join(out)+"\n")
print("\n".join(out))
