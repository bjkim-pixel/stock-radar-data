import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 11-30 미매수 사유"]
c.execute("select strategy_id,status,payload from auto_runs where trade_date='2026-11-30' order by strategy_id")
for sid,st,p in c.fetchall():
    if sid not in ('intraday-default','intraday-mwn2lizr','ignite-default','intraday-mww443av'): continue
    pr=p.get('params') or {}
    O.append(f"\n## {sid} status={st} 승인방식={pr.get('approveMode')} maxPick/최대종목={pr.get('maxPicks') or pr.get('maxPositions') or pr.get('maxOrdersDay')} 키={[k for k in pr if 'max' in k.lower() or 'approve' in k.lower() or 'pick' in k.lower()]}")
    O.append("decisions: "+json.dumps(p.get('decisions'),ensure_ascii=False)[:600]+" | decision: "+json.dumps(p.get('decision'),ensure_ascii=False)[:300])
    O.append("params(제한 관련): "+json.dumps({k:v for k,v in pr.items() if any(x in k.lower() for x in ('max','approve','limit','cap','pick','chase','rise','cttr','recheck','smart'))},ensure_ascii=False)[:900])
    for pk in p.get('picks',[]):
        o=(p.get('orders') or {}).get(pk['code'])
        O.append(f"- R{pk.get('round')} {pk['name']}({pk['code']}) 점수{pk.get('score')} 선정가{pk.get('price')} {pk.get('changePct')}% | 주문: {json.dumps(o,ensure_ascii=False)[:380] if o else '없음'}")
    for nb in (p.get('notBought') or [])[:12]: O.append("  notBought: "+json.dumps(nb,ensure_ascii=False)[:260])
    for sk in (p.get('skipped') or [])[:12]: O.append("  skipped: "+json.dumps(sk,ensure_ascii=False)[:200])
    lg=p.get('log') or []
    O.append(f"log {len(lg)}줄(승인·주문 관련 발췌):")
    for l in lg:
        t=l.get('text','') if isinstance(l,dict) else str(l)
        if any(k in t for k in ('승인','선택','한도','주문','실패','패스','미선택')): O.append("  · "+str(l.get('t',''))[11:19]+" "+t[:230])
open("why_nobuy.md","w",encoding="utf-8").write("\n".join(O)); print(len(O))
