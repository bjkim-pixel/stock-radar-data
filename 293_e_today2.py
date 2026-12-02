import os, psycopg2, psycopg2.extras, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
o=[]
def q(sql,a=()):
    c.execute(sql,a); return c.fetchall()
for r in q("select strategy_id,status,payload from auto_runs where trade_date=current_date and strategy_id like 'overhead%%'"):
    p=r["payload"] if isinstance(r["payload"],dict) else json.loads(r["payload"])
    o.append(f"## {r['strategy_id']} {r['status']} keys={list(p.keys())}")
    for k in ("picks","cands","candidates"):
        if k in p: o.append(k+": "+json.dumps(p[k],ensure_ascii=False)[:3500])
    for l in p.get("log",[]):
        if l.get("k") in ("select","order","filled","approve","round","notice"): o.append(f"{l.get('t','')[11:19]} {l.get('k')} {l.get('text','')[:260]}")
o.append("## diag E (overhead-default) 전체 단계별 건수")
for r in q("select stage,count(*) n from auto_diag where trade_date=current_date and strategy_id='overhead-default' group by 1"): o.append(str(dict(r)))
o.append("## 오늘 매수 주문(전체 전략) plan 일부")
for r in q("select created_at,code,name,qty,avg_price,reason,plan from paper_orders where side='buy' and created_at>=current_date order by created_at"):
    o.append(f"{str(r['created_at'])[11:19]} {r['code']} {r['name']} {r['qty']}주 {r['avg_price']} {json.dumps(r['plan'],ensure_ascii=False)[:200]}")
open("e_today2.md","w").write("\n".join(o))
