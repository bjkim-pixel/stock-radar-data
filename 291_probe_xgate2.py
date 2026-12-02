import os, psycopg2, psycopg2.extras
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
o=[]
for t in ("stock_dividends","stock_earnings"):
    c.execute(f"select * from {t} where code='356680' order by 2 limit 40"); r=c.fetchall()
    o.append(f"## {t}: {len(r)}행")
    for x in r[:30]: o.append("- "+str({k:v for k,v in x.items() if v is not None})[:300])
open("xgate2.md","w").write("\n".join(o))
