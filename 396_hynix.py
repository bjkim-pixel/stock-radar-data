import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
cur.execute("select column_name from information_schema.columns where table_name='daily_flow' order by ordinal_position");o.append("daily_flow cols: "+",".join(r[0] for r in cur.fetchall()))
cur.execute("select table_name,column_name from information_schema.columns where table_schema='public' and table_name='v_stock_chart' order by ordinal_position");o.append("v_stock_chart: "+",".join(r[1] for r in cur.fetchall()))
cur.execute("select trade_date,close,foreign_cum,inst_cum,individual_cum,corp_other_cum from public.v_stock_chart where code='000660' and trade_date in (select max(trade_date) from public.v_stock_chart where code='000660') or (code='000660' and trade_date='2026-06-12')");
for r in cur.fetchall(): o.append(str(r))
cur.execute("select to_char(sum(corp_other_net)/1e8,'FM999,999,999') from public.daily_flow where code='000660' and trade_date>='2026-06-12'") if False else None
cur.execute("select count(*),min(trade_date),max(trade_date) from public.daily_flow where code='000660'");o.append("flow rows "+str(cur.fetchone()))
open("396_hynix.md","w").write("\n".join(o))
