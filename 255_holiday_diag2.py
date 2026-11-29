# -*- coding: utf-8 -*-
import os, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); D = "2026-11-28"; O = ["# 휴장일 행 점검(전체 date 컬럼)\n"]
c.execute("""select c.table_name,c.column_name from information_schema.columns c join information_schema.tables t on t.table_schema=c.table_schema and t.table_name=c.table_name and t.table_type='BASE TABLE'
  where c.table_schema='public' and c.data_type='date' order by 1,2""")
for t, col in c.fetchall():
    try:
        c.execute(f'select count(*) from public."{t}" where "{col}"=%s', (D,)); n = c.fetchone()[0]
        if n: O.append(f"- {t}.{col}: {n}행")
    except Exception as e: c.connection.rollback()
c.execute("select * from global_series_daily where trade_date=%s limit 60", (D,)); cols = [d[0] for d in c.description]
O.append(f"\n## global_series_daily 컬럼 {cols}")
i = cols.index("series") if "series" in cols else (cols.index("code") if "code" in cols else 1)
O.append("- 11-28 항목: " + ", ".join(sorted({str(r[i]) for r in c.fetchall()})))
c.execute("select * from record_wt where trade_date=%s", (D,)); O.append(f"- record_wt: {c.fetchall()[:4]}")
c.execute("select * from market_regime where trade_date=%s", (D,)); O.append(f"- market_regime: {c.fetchall()[:2]}")
open("holiday_diag2.md", "w", encoding="utf-8").write("\n".join(O)); print("\n".join(O))
