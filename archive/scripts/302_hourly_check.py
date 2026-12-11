import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select trade_date,hour,count(*),min(src),max(collected_at at time zone 'Asia/Seoul') from intraday_hourly group by 1,2 order by 1,2")
o=[str(r) for r in c.fetchall()] or ["행 없음"]
c.execute("select * from intraday_hourly where code='005930' order by trade_date,hour limit 12")
o+= [str(r) for r in c.fetchall()]
open("hourly_check.md","w").write("\n".join(o))
