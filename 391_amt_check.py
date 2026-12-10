import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
cur.execute("select trade_date,count(*),count(*) filter (where trade_amount>0) from public.daily_price where trade_date>='2026-12-01' group by 1 order by 1")
for r in cur.fetchall(): o.append(f"daily_price {r}")
cur.execute("select trade_date,count(*),count(*) filter (where trade_amount>0) from public.v_screener where trade_date>='2026-12-01' group by 1 order by 1")
for r in cur.fetchall(): o.append(f"v_screener {r}")
open("391_amt_check.md","w").write("\n".join(o))
