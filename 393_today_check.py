import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
for t in ("daily_price","v_screener"):
    cur.execute(f"select trade_date,count(*),count(*) filter (where close>0),count(*) filter (where trade_amount>0),count(*) filter (where is_partial) from public.daily_price where trade_date>='2026-12-08' group by 1 order by 1" if t=="daily_price" else "select trade_date,count(*),count(*) filter (where close>0),count(*) filter (where trade_amount>0),count(*) filter (where ma60>0),count(*) filter (where ma120>0),count(*) filter (where high_period>0) from public.v_screener where trade_date>='2026-12-08' group by 1 order by 1")
    for r in cur.fetchall(): o.append(f"{t} {r}")
cur.execute("select trade_date,count(*),count(*) filter (where foreign_net is not null) from public.investor_daily where trade_date>='2026-12-08' group by 1 order by 1") if False else None
open("393_today_check.md","w").write("\n".join(o))
