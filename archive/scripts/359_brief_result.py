import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor()
cur.execute("select result from ai_brief where trade_date='2026-12-04' and round=0");r=cur.fetchone()[0]
o=["keys: "+", ".join(r.keys())]
for k in ("global_view","sector_trust","leaders","semi_flow"):o.append("\n## "+k+"\n"+json.dumps(r.get(k),ensure_ascii=False,indent=1)[:2500])
open("359_brief_result.md","w").write("\n".join(o))
