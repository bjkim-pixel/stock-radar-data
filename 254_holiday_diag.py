# -*- coding: utf-8 -*-
"""휴장일(2026-11-28 토) 날짜로 들어간 행이 어느 테이블에 얼마나 있는지 점검(읽기 전용)."""
import os, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); D = "2026-11-28"; P = "2026-11-27"; O = [f"# 휴장일({D}) 날짜 행 점검\n"]
c.execute("""select c.table_name,c.column_name from information_schema.columns c join information_schema.tables t on t.table_schema=c.table_schema and t.table_name=c.table_name and t.table_type='BASE TABLE'
  where c.table_schema='public' and c.data_type='date' and c.column_name in ('trade_date','date','dt','snap_date','asof','d','day','ymd') order by 1""")
for t, col in c.fetchall():
    try:
        c.execute(f'select count(*) filter (where "{col}"=%s), count(*) filter (where "{col}"=%s), max("{col}") from public."{t}"', (D, P))
        a, b, m = c.fetchone()
        if a: O.append(f"- {t}.{col}: {D} {a}행 · {P} {b}행 · 최신 {m}")
    except Exception as e: c.connection.rollback(); O.append(f"- {t}.{col}: 오류 {str(e)[:80]}")
c.execute("select count(*),count(*) filter (where volume=0),count(*) filter (where close=open and open=high and high=low) from daily_price where trade_date=%s", (D,)); O.append(f"\n- daily_price {D}: 행/거래량0/시고저종같음 = {c.fetchone()}")
c.execute("select count(*),count(*) filter (where volume=0) from etf_daily where trade_date=%s", (D,)); O.append(f"- etf_daily {D}: 행/거래량0 = {c.fetchone()}")
open("holiday_diag.md", "w", encoding="utf-8").write("\n".join(O)); print("\n".join(O))
