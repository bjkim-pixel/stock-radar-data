import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
cur.execute(open("382_mcap_gdp.sql",encoding="utf-8").read())
cur.execute("select market,count(*),min(wk),max(wk) from market_cap_weekly group by 1")
open("385_mcap_view.md","w").write(str(cur.fetchall()))
