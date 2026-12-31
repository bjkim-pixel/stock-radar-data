# -*- coding: utf-8 -*-
"""읽기 전용(2026-12-31): sector_daily 금융 25 vs v 26 — close<=0 종목 확인."""
import os, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
cur.execute("""
select s.code, s.name, p.close, p.trade_amount
from daily_price p join stocks s on s.code=p.code join v_stock_sector v on v.code=p.code
where p.trade_date='2026-12-30' and s.security_type='STOCK' and v.sector='금융'
  and not (p.close > 0)
""")
out.append("## 금융 중 12-30 close<=0")
for r in cur.fetchall():
    out.append("- " + " | ".join(str(x) for x in r))
cur.execute("""select p.close, p.trade_amount from daily_price p where p.code='123890' and p.trade_date='2026-12-30'""")
out.append("한국자산신탁 12-30: " + str(cur.fetchall()))
open("_probe_sector9_diff2.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
