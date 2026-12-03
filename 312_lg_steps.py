import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
o=[]
c.execute("select * from paper_fills where code='064400' and ts>=current_date order by ts") if False else None
c.execute("select column_name from information_schema.columns where table_name='paper_positions'"); o.append(str([r[0] for r in c.fetchall()]))
c.execute("select * from paper_positions where code='064400' order by 1 limit 3"); o+= [str(r)[:1500] for r in c.fetchall()]
c.execute("select table_name from information_schema.tables where table_name like 'paper%' or table_name like 'auto%'"); o.append(str(c.fetchall()))
open("lg_steps.md","w").write("\n".join(o))
