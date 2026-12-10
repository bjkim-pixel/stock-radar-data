import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
cur.execute("select trade_date,count(*),count(*) filter (where trade_amount>0),count(*) filter (where close>0) from public.daily_price where trade_date>='2026-11-24' group by 1 order by 1")
for r in cur.fetchall(): o.append(f"daily_price {r}")
cur.execute("select trade_date,count(*),count(*) filter (where trade_amount>0) from public.v_screener where trade_date>='2026-11-24' group by 1 order by 1")
for r in cur.fetchall(): o.append(f"v_screener {r}")
cur.execute("select pg_get_viewdef('public.v_screener'::regclass,true)");o.append(cur.fetchone()[0][:3500])
cur.execute("select table_name from information_schema.columns where column_name='trade_amount' and table_schema='public'");o.append(str(cur.fetchall()))
open("390_amt_zero.md","w").write("\n".join(o))
