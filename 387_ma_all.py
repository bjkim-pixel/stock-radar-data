import os,json,psycopg2
from psycopg2.extras import Json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=False;cur=c.cursor()
o=[]
for sid in ("intraday-default","intraday-mwn2lizr","intraday-mww443av","ignite-default","pullback-default"):
    cur.execute("select version,params from public.auto_strategies where id=%s for update",(sid,))
    r=cur.fetchone()
    if not r: o.append(f"{sid}: 없음");continue
    v,p=r;new=dict(p);ch=[]
    for k,l,t in (("maTrend","종가>60일선>120일선(정배열)",True),("maAbove120","종가>120일선 단독",False)):
        if p.get(k)!=t: ch.append({"key":k,"label":l,"from":str(p.get(k)).lower(),"to":str(t).lower()});new[k]=t
    if not ch: o.append(f"{sid}: 변경 없음");continue
    cur.execute("update public.auto_strategies set params=%s,version=%s,updated_at=now() where id=%s",(Json(new),v+1,sid))
    cur.execute("insert into public.auto_strategy_versions(strategy_id,version,params,changed,who,at) values(%s,%s,%s,%s,'claude(요청)',now())",(sid,v+1,Json(new),Json(ch)))
    o.append(f"{sid}: v{v}→v{v+1} {[x['key']+':'+x['from']+'→'+x['to'] for x in ch]}")
c.commit()
cur.execute("select id,version,params->'maTrend',params->'maAbove120' from public.auto_strategies where id in ('intraday-default','intraday-mwn2lizr','ignite-default','pullback-default','intraday-mww443av') order by id")
o.append(str(cur.fetchall()))
open("387_ma_all.md","w").write("\n".join(o))
