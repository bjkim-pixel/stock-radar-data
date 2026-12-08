import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# find"]
cur.execute("select code,name,market,sector from public.stocks where name ilike any(array['%라온%','%파수%','%싸이버%','%사이버%']) or code in ('042510','150900') order by code")
for r in cur.fetchall():o.append(str(r))
cur.execute("select distinct sector from public.stocks where sector ilike '%보안%'");o.append("sectors: "+str(cur.fetchall()))
cur.execute("select count(*) from public.stocks where sector='보안'");o.append("보안 count: %s"%cur.fetchone()[0])
open("369_find_sec.md","w").write("\n".join(o))
