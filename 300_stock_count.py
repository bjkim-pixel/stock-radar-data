import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
o=[]
c.execute("select column_name from information_schema.columns where table_name='stocks'"); cols=[r[0] for r in c.fetchall()]; o.append("stocks cols: "+",".join(cols))
c.execute("select count(*) from stocks"); o.append(f"stocks 전체 {c.fetchone()[0]}")
for k in ("market","is_etf","type","kind","asset_type"):
    if k in cols:
        c.execute(f"select {k},count(*) from stocks group by 1 order by 2 desc"); o.append(k+": "+str(c.fetchall()))
c.execute("select max(trade_date) from daily_price"); d=c.fetchone()[0]; o.append(f"최근 일봉일 {d}")
c.execute("select count(distinct code) from daily_price where trade_date=%s",(d,)); o.append(f"그날 일봉 종목 {c.fetchone()[0]}")
c.execute("select count(*) from daily_price where trade_date=%s and trade_amount>=1e9",(d,)); o.append(f"거래대금 10억↑ {c.fetchone()[0]}")
c.execute("select count(*) from daily_price where trade_date=%s and trade_amount>=1e10",(d,)); o.append(f"거래대금 100억↑ {c.fetchone()[0]}")
open("stock_count.md","w").write("\n".join(o))
