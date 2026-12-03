import os, psycopg2, time
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit=True; c=con.cursor(); o=[]
SQL="select * from v_market_overview order by trade_date asc"
def run(label):
    ts=[]
    for _ in range(3):
        t0=time.time(); c.execute(SQL); c.fetchall(); ts.append(round(time.time()-t0,2))
    o.append(f"{label}: {ts}s")
c.execute("set statement_timeout='60s'")
run("현재(통계 11/28 기준)")
c.execute("set enable_nestloop=off"); run("nested loop 끔(해시조인 유도)"); c.execute("reset enable_nestloop")
c.execute("begin"); c.execute("analyze daily_price"); c.execute("analyze daily_flow"); run("ANALYZE 직후(롤백 예정)")
c.execute("explain select * from v_market_overview"); o+= [x[0] for x in c.fetchall()][8:20]
c.execute("rollback")
c.execute("select count(*) from daily_flow f join daily_price p on p.trade_date=f.trade_date and p.code=f.code where p.trade_date>='2025-09-01'"); o.append("조인 행 "+str(c.fetchone()))
open("mo2.md","w").write("\n".join(map(str,o)))
