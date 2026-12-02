import os, psycopg2, psycopg2.extras, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
o=[]
def q(sql,a=()):
    c.execute(sql,a); return c.fetchall()
cols=lambda t:[r["column_name"] for r in q("select column_name from information_schema.columns where table_name=%s",(t,))]
o.append("auto_runs cols: "+",".join(cols("auto_runs"))); o.append("paper_fills cols: "+",".join(cols("paper_fills"))); o.append("paper_orders cols: "+",".join(cols("paper_orders"))); o.append("auto_diag cols: "+",".join(cols("auto_diag")))
r=q("select * from auto_runs where trade_date=current_date and strategy_id='overhead-default' order by 1 limit 50") if "trade_date" in cols("auto_runs") else []
o.append(f"## auto_runs overhead 오늘 {len(r)}건")
for x in r: o.append(json.dumps({k:(str(v)[:600]) for k,v in x.items()},ensure_ascii=False))
r=q("select trade_date,code,stage,fails,v,best_at,pass_at,pass_px from auto_diag where trade_date=current_date and strategy_id='overhead-default' and stage in ('pass','rank') order by pass_at")
o.append(f"## auto_diag 통과/순위밖 {len(r)}건")
for x in r: o.append(json.dumps({k:str(v)[:300] for k,v in x.items()},ensure_ascii=False))
open("e_today.md","w").write("\n".join(o))
