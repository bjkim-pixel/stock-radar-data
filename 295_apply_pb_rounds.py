import os, psycopg2
from psycopg2.extras import Json
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor()
sid='pullback-default'; new={'selectAt':'09:30','roundMin':30,'roundEnd':'15:00'}
c.execute("select version,params,enabled from auto_strategies where id=%s",(sid,)); row=c.fetchone()
if not row: open("apply_pb.md","w").write("행 없음"); raise SystemExit
v,p,en=row; ch=[{'key':k,'from':p.get(k),'to':x} for k,x in new.items() if p.get(k)!=x]
if ch:
    p.update(new); v+=1
    c.execute("update auto_strategies set params=%s,version=%s,updated_at=now() where id=%s",(Json(p),v,sid))
    c.execute("insert into auto_strategy_versions(strategy_id,version,params,changed,who,at) values(%s,%s,%s,%s,%s,now())",(sid,v,Json(p),Json(ch),'claude')); c0.commit()
c.execute("select version,enabled,params->>'selectAt',params->>'roundMin',params->>'roundEnd' from auto_strategies where id=%s",(sid,))
open("apply_pb.md","w").write("변경 "+str(ch)+"\n결과 "+str(c.fetchone()))
