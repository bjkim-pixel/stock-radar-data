import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# ignite runs"]
cur.execute("select column_name from information_schema.columns where table_name='auto_runs' order by ordinal_position");o.append("cols: "+",".join(r[0] for r in cur.fetchall()))
cur.execute("select trade_date,strategy_id,length(coalesce(to_json(a)::text,'')) from public.auto_runs a where trade_date>='2026-11-25' and strategy_id ilike '%ignite%' order by trade_date desc,strategy_id")
rows=cur.fetchall();o.append("ignite runs: %d"%len(rows))
for r in rows:o.append(str(r))
cur.execute("select distinct strategy_id from public.auto_runs where trade_date>='2026-11-25' order by 1");o.append("strategies seen: "+", ".join(r[0] for r in cur.fetchall()))
cur.execute("select to_json(a)::text from public.auto_runs a where trade_date>='2026-11-25' and strategy_id ilike '%ignite%' order by trade_date desc limit 3")
for (t,) in cur.fetchall():o.append("\n## sample\n"+t[:2500])
cur.execute("select value::text from public.auto_config where key='main'")
v=cur.fetchone()
if v:
    j=json.loads(v[0]);o.append("\ncfg keys: "+",".join(j.keys()))
    for k,x in j.items():
        if 'ignite' in k.lower() or (isinstance(x,(dict,list)) and 'ignite' in json.dumps(x)[:3000].lower()):o.append("%s: %s"%(k,json.dumps(x,ensure_ascii=False)[:1500]))
open("367_ignite_runs.md","w").write("\n".join(o))
