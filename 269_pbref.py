import os, psycopg2, json
from psycopg2.extras import Json
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor()
c.execute("select version,params from auto_strategies where id='pullback-default'"); v,p=c.fetchone()
old=p.get('pbRef')
if old!='close':
    p['pbRef']='close'; v+=1
    c.execute("update auto_strategies set params=%s,version=%s,updated_at=now() where id='pullback-default'",(Json(p),v))
    c.execute("insert into auto_strategy_versions(strategy_id,version,params,changed,who,at) values('pullback-default',%s,%s,%s,%s,now())",(v,Json(p),Json([{'key':'pbRef','from':old,'to':'close'}]),'claude'))
    c0.commit()
c.execute("select version,params->>'pbRef',params->>'pbWMin',params->>'pbMaxAge' from auto_strategies where id='pullback-default'")
open("pbref.md","w").write(str(c.fetchone())); print(old)
