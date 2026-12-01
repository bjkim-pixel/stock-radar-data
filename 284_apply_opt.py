import os, psycopg2
from psycopg2.extras import Json
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor()
c.execute("select version,params from auto_strategies where id='ignite-default'"); v,p=c.fetchone()
old=p.get('optMin')
if old!=4:
    p['optMin']=4; v+=1
    c.execute("update auto_strategies set params=%s,version=%s,updated_at=now() where id='ignite-default'",(Json(p),v))
    c.execute("insert into auto_strategy_versions(strategy_id,version,params,changed,who,at) values('ignite-default',%s,%s,%s,%s,now())",(v,Json(p),Json([{'key':'optMin','from':old,'to':4}]),'claude')); c0.commit()
c.execute("select version,params->>'optMin' from auto_strategies where id='ignite-default'")
open("apply_opt.md","w").write("OK "+str(c.fetchone()))
