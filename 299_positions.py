import os, psycopg2, psycopg2.extras, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
o=[]
for r in c.execute("select 1") or []: pass
c.execute("select code,name,qty,avg_price,opened_at at time zone 'Asia/Seoul' opened,updated_at at time zone 'Asia/Seoul' upd,plan from paper_positions order by opened_at")
for r in c.fetchall():
    pl=r["plan"] if isinstance(r["plan"],dict) else (json.loads(r["plan"]) if r["plan"] else {})
    o.append(json.dumps({"code":r["code"],"name":r["name"],"qty":str(r["qty"]),"avg":str(r["avg_price"]),"opened":str(r["opened"])[:16],"upd":str(r["upd"])[:16],"plan":{k:v for k,v in pl.items() if k!="steps"}},ensure_ascii=False))
open("positions.md","w").write("\n".join(o))
