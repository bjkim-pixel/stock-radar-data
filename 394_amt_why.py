import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
for d in ("2026-12-04","2026-12-07","2026-12-08","2026-12-09","2026-12-10"):
    cur.execute("select source,is_partial,count(*),count(*) filter (where trade_amount>0),count(*) filter (where trade_amount is null),count(*) filter (where trade_amount=0),count(*) filter (where volume>0),min(collected_at),max(collected_at) from public.daily_price where trade_date=%s group by 1,2",(d,))
    for r in cur.fetchall(): o.append(f"{d} {r}")
cur.execute("select trade_date,code,trade_amount,volume,close,source from public.daily_price where trade_date in ('2026-12-07','2026-12-09') and trade_amount>0")
for r in cur.fetchall(): o.append(f"has {r}")
open("394_amt_why.md","w").write("\n".join(o))
