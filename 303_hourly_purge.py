import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cu=c.cursor()
cu.execute("select count(*) from intraday_hourly where volume=0 or (open=high and high=low and low=close and volume<=0)")
n=cu.fetchone()[0]
cu.execute("select code,hour,open,close,volume,src from intraday_hourly where code='064400' order by trade_date,hour")
o=["zero-volume rows: %d"%n]+[str(r) for r in cu.fetchall()]
cu.execute("delete from intraday_hourly where volume=0")
o.append("deleted %d"%cu.rowcount); c.commit()
open("hourly_purge.md","w").write("\n".join(o))
