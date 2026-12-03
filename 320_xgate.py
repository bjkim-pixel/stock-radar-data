import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
o=[]
c.execute("select code,name from stocks where name like %s or name ilike %s",('%엑스게이트%','%xgate%'))
S=c.fetchall(); o.append("stocks "+str(S))
codes=[s[0] for s in S]
for code in codes:
    c.execute("select strategy_id,stage,fails,reasons,v,updated_at from auto_diag where trade_date=current_date and code=%s order by updated_at",(code,))
    for x in c.fetchall(): o.append("diag "+json.dumps(x,default=str,ensure_ascii=False)[:900])
    c.execute("select hour,open,close,volume from intraday_hourly where code=%s and trade_date=current_date order by hour",(code,))
    for x in c.fetchall(): o.append("hour "+str(x))
    c.execute("select * from v_stock_chart where code=%s order by 2 desc limit 3",(code,))
    for x in c.fetchall(): o.append("chart "+str(x)[:300])
c.execute("select payload from auto_runs where trade_date=current_date and strategy_id='pullback-default'")
r=c.fetchone()
if r:
    P=r[0]
    o.append("roundN=%s eveAt=%s"%(P.get('roundN'),P.get('eveAt')))
    for k in ('rejected','log'):
        for x in (P.get(k) or []):
            if any(code in str(x) for code in codes) or '엑스게이트' in str(x): o.append(k+" "+str(x)[:400])
open("xgate.md","w").write("\n".join(o))
