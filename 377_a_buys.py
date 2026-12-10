import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# A strategy"]
cur.execute("select id,params from public.auto_strategies where id='intraday-default'")
for r in cur.fetchall():o.append(str(r)[:3000])
cur.execute("select column_name from information_schema.columns where table_name='auto_runs'")
o.append(str([r[0] for r in cur.fetchall()]))
cur.execute("select trade_date,status,jsonb_array_length(coalesce(payload->'picks','[]'::jsonb)) from public.auto_runs where strategy_id='intraday-default' order by trade_date desc limit 12")
for r in cur.fetchall():o.append(str(r))
open("377_a_buys.md","w").write("\n".join(o))
