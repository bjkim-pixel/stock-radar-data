import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("""select s.code,s.name,s.market,s.is_active from stocks s where s.security_type='STOCK' and s.is_active=true
 and not exists (select 1 from intraday_hourly h where h.code=s.code and h.trade_date=current_date and h.hour=10) order by 1""")
o=[str(r) for r in c.fetchall()]
open("nohour.md","w").write("\n".join(o) or "없음")
