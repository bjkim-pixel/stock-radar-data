import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select status,payload from auto_runs where trade_date=current_date and strategy_id='pullback-default'")
r=c.fetchone(); o=[]
if not r: o.append("D 오늘 기록 없음")
else:
    st,P=r; o.append(f"status={st} roundN={P.get('roundN')} eveAt={P.get('eveAt')} picks={[ (p.get('name'),p.get('price')) for p in P.get('picks',[])]}")
    for l in (P.get('log') or [])[-8:]: o.append(str(l)[:300])
    for k,v in (P.get('orders') or {}).items(): o.append(f"order {k} {v.get('st')} {v.get('buy')} {v.get('why','')}")
    for x in (P.get('rejected') or [])[-10:]: o.append("rej "+str(x)[:200])
c.execute("select enabled,params->>'pbEveOn',params->>'pbHourGate' from auto_strategies where id='pullback-default'"); o.append("strategy "+str(c.fetchone()))
c.execute("select code,stage,fails from auto_diag where trade_date=current_date and strategy_id='pullback-default' order by updated_at desc limit 10")
for x in c.fetchall(): o.append("diag "+str(x)[:220])
open("d_eve.md","w").write("\n".join(o))
