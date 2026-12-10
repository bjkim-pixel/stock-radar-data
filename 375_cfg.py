import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# cfg"]
cur.execute("select key,length(value::text) from public.auto_config");o.append(str(cur.fetchall()))
cur.execute("select value::text from public.auto_config where key='main'");j=json.loads(cur.fetchone()[0])
o.append("keys: "+",".join(j.keys()))
S=j.get("strategies") or j.get("intraday") or []
for k,x in j.items():
    if isinstance(x,list) and x and isinstance(x[0],dict) and 'id' in x[0]:
        o.append("list "+k)
        for r in x:o.append("  %s | %s | enabled=%s kind=%s builtin=%s"%(r.get('id'),r.get('name'),r.get('enabled'),r.get('kind'),r.get('builtin')))
open("375_cfg.md","w").write("\n".join(o))
