import os,json,psycopg2
from psycopg2.extras import Json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=False;cur=c.cursor()
cur.execute("select version,params from public.auto_strategies where id='intraday-default' for update")
v,p=cur.fetchone()
new=dict(p);ch=[]
for k,l,t in [('altFlowOn','대체 후보 수급 보충',False),('cttrMin','체결강도 하한',120),('amtMinEok','거래대금 하한(억)',300)]:
    ch.append({'key':k,'label':l,'from':str(p.get(k)).lower(),'to':str(t).lower()});new[k]=t
cur.execute("update public.auto_strategies set params=%s,version=%s,updated_at=now() where id='intraday-default'",(Json(new),v+1))
cur.execute("insert into public.auto_strategy_versions(strategy_id,version,params,changed,who,at) values('intraday-default',%s,%s,%s,'claude(요청)',now())",(v+1,Json(new),Json(ch)))
c.commit()
cur.execute("select version,params->'altFlowOn',params->'cttrMin',params->'amtMinEok' from public.auto_strategies where id='intraday-default'")
open("378_a_tune.md","w").write(str(cur.fetchall()))
