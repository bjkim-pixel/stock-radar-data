import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
cur.execute("notify pgrst, 'reload schema'")
cur.execute("select column_name from information_schema.columns where table_name='gap_open' order by ordinal_position")
cols=[r[0] for r in cur.fetchall()]
cur.execute("select count(*),count(trade_amount) from public.gap_open")
open("362_pgrst_reload.md","w").write("reload sent\ncols %s\ncount/with amount %s\n"%(cols,cur.fetchone()))
