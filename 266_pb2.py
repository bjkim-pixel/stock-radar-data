import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 점검2"]
c.execute("select key,left(value::text,150) from auto_config"); O+= [str(r) for r in c.fetchall()]
c.execute("""select p.trade_date,s.name,p.open,p.high,p.low,p.close,p.change_pct,p.weight_per_share from daily_price p join stocks s on s.code=p.code where s.name in ('한화솔루션','NHN') and p.trade_date between '2026-11-02' and '2026-11-12' order by 2,1""")
O+= [str(r) for r in c.fetchall()]
c.execute("""select trade_date,count(*),sum((open=close)::int),sum((open is null or open=0)::int) from daily_price where trade_date>='2026-10-20' group by 1 order by 1""")
O+= [str(r) for r in c.fetchall()]
open("pb2.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
