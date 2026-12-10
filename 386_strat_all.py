import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
cur.execute("select id,name,kind,enabled,archived,params from public.auto_strategies order by created_at asc")
o=[]
for i,n,k,e,a,p in cur.fetchall():
    o.append(f"## {i} | {n} | {k} | enabled={e} archived={a}")
    o.append(json.dumps(p,ensure_ascii=False))
open("386_strat_all.md","w").write("\n".join(o))
