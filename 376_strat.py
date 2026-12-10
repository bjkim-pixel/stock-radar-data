import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# strategies"]
cur.execute("select id,name,kind,enabled,archived,created_at::text from public.auto_strategies order by created_at")
for r in cur.fetchall():o.append(str(r))
open("376_strat.md","w").write("\n".join(o))
