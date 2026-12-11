import os, psycopg2
from psycopg2.extras import Json
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor()
c.execute("select version,params from auto_strategies where id='pullback-default'"); v,p=c.fetchone()
new={'pbBarAmtX':3,'pbHoldDays':0,'pbBodyPct':8}
ch=[{'key':k,'from':p.get(k),'to':x} for k,x in new.items() if p.get(k)!=x]
if ch:
    p.update(new); v+=1
    c.execute("update auto_strategies set params=%s,version=%s,updated_at=now() where id='pullback-default'",(Json(p),v))
    c.execute("insert into auto_strategy_versions(strategy_id,version,params,changed,who,at) values('pullback-default',%s,%s,%s,%s,now())",(v,Json(p),Json(ch),'claude')); c0.commit()
c.execute("select version,params from auto_strategies where id='pullback-default'"); v,p=c.fetchone()
open("pb_apply.md","w").write(f"v{v} "+str({k:p.get(k) for k in sorted(p) if k.startswith('pb') or k in('capMinEok','stopPct','tp1Pct','tp2Pct')})+f" changed={ch}")
