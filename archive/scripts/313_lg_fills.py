import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
o=[]
c.execute("select * from paper_fills where code='064400' and ts>=now()-interval '2 days' order by ts"); cols=[d[0] for d in c.description]; o.append(str(cols)); o+=[str(r) for r in c.fetchall()]
c.execute("select * from paper_orders where code='064400' and created_at>=now()-interval '2 days' order by created_at"); cols=[d[0] for d in c.description]; o.append(str(cols)); o+=[str(r)[:600] for r in c.fetchall()]
open("lg_fills.md","w").write("\n".join(o))
