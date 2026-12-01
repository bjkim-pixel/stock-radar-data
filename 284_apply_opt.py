import os, psycopg2
from psycopg2.extras import Json
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor()
out=[]
for sid in ('ignite-default','intraday-mww443av'):
    c.execute("select version,params from auto_strategies where id=%s",(sid,)); row=c.fetchone()
    if not row: out.append(sid+" 없음"); continue
    v,p=row; old=p.get('optMin')
    if old!=5:
        p['optMin']=5; v+=1
        c.execute("update auto_strategies set params=%s,version=%s,updated_at=now() where id=%s",(Json(p),v,sid))
        c.execute("insert into auto_strategy_versions(strategy_id,version,params,changed,who,at) values(%s,%s,%s,%s,%s,now())",(sid,v,Json(p),Json([{'key':'optMin','from':old,'to':5}]),'claude')); c0.commit()
    c.execute("select version,params->>'optMin' from auto_strategies where id=%s",(sid,)); out.append(sid+" "+str(c.fetchone()))
open("apply_opt.md","w").write("OK "+" | ".join(out))
