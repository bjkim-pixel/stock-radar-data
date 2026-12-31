# -*- coding: utf-8 -*-
"""읽기 전용(2026-12-31): 금융 v_stock_sector 26 vs sector_daily 25 차이 1종목 확인."""
import os, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
cur.execute("""
select s.code, s.name, s.market, s.is_active,
 (select max(trade_date)::text from daily_price p where p.code=s.code) mx,
 (select count(*) from daily_price p where p.code=s.code and p.trade_date='2026-12-30') d30
from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and v.sector='금융'
  and not exists (select 1 from daily_price p where p.code=s.code and p.trade_date='2026-12-30')
order by s.name""")
out.append("## 2026-12-30 daily_price 없는 금융 종목")
for r in cur.fetchall():
    out.append("- " + " | ".join(str(x) for x in r))
cur.execute("select count(*) from stocks s join v_stock_sector v on v.code=s.code where s.security_type='STOCK' and v.sector='금융' and s.code in (select code from daily_price where trade_date='2026-12-30')")
out.append("금융 중 12-30 시세 보유: " + str(cur.fetchone()[0]))
cur.execute("select stock_count, trade_date::text from sector_daily where sector='금융' order by trade_date desc limit 5")
out.append("금융 sector_daily 최근: " + str(cur.fetchall()))
open("_probe_sector9_diff.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
