import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 스피어 A전략 11-30 + C 파라미터"]
c.execute("select strategy_id||' '||trade_date::text,payload from auto_runs where trade_date>='2026-11-27'")
for sid,p in c.fetchall():
    O.append(f"[{sid}] picks={len(p.get('picks',[]))}")
    for pk in p.get('picks',[]):
        if pk['code']=='347700':
            O.append(f"{sid} {p.get('date')} pick: "+json.dumps({k:pk.get(k) for k in ('round','score','amt','price','open','changePct','alt','altSum','reasons','m','parts')},ensure_ascii=False)[:1500])
            O.append("order: "+json.dumps((p.get('orders') or {}).get('347700'),ensure_ascii=False)[:500])
    for l in p.get('log') or []:
        t=l.get('text','') if isinstance(l,dict) else str(l)
        if '스피어' in t: O.append("  log "+str(l.get('t',''))[11:19]+" "+t[:200])
    O.append(f"{sid} params amtMinEok={((p.get('params') or {}).get('amtMinEok'))} altFlowOn={((p.get('params') or {}).get('altFlowOn'))}")
c.execute("select params from auto_strategies where id='ignite-default'")
O.append("C params: "+json.dumps(c.fetchone()[0],ensure_ascii=False))
open("speer.md","w",encoding="utf-8").write("\n".join(O))
