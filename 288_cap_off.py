import os, psycopg2, json
from psycopg2.extras import Json
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor(); O=[]
c.execute("select id,name,kind,enabled,archived,version,params from auto_strategies order by created_at")
for sid,name,kind,en,arch,v,p in c.fetchall():
    mode=p.get('execMode') or 'paper'; lo,hi=p.get('capMinEok'),p.get('capMaxEok')
    if mode!='paper' and sid not in ('intraday-mwn2lizr','intraday-mww443av'):
        O.append(f"SKIP(실전/드라이런 {mode}) {sid} {name} cap {lo}~{hi}"); continue
    if lo==0 and hi in (0,None): O.append(f"= {sid} {name} 이미 제한 없음"); continue
    p2=dict(p); p2['capMinEok']=0; p2['capMaxEok']=0; v2=(v or 1)+1
    c.execute("update auto_strategies set params=%s,version=%s,updated_at=now() where id=%s",(Json(p2),v2,sid))
    c.execute("insert into auto_strategy_versions(strategy_id,version,params,changed,who,at) values(%s,%s,%s,%s,%s,now())",(sid,v2,Json(p2),Json([{'key':'capMinEok','from':lo,'to':0},{'key':'capMaxEok','from':hi,'to':0}]),'claude'))
    O.append(f"OK {sid} {name} [{kind}{'' if en else ' 꺼짐'}{' 보관' if arch else ''}] cap {lo}~{hi} -> 0~0 (v{v2})")
c0.commit(); open("cap_off.md","w",encoding="utf-8").write("\n".join(O))
