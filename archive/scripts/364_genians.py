import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor()
o=["# 지니언스 263860"]
cur.execute("select rk,trade_date,w from record_wt where code='263860' order by rk");o.append("record_wt: %s"%cur.fetchall())
cur.execute("select trade_date,weight_per_share,foreign_cum,inst_cum from v_stock_chart where code='263860' and trade_date>='2026-11-09' order by 1");o.append("v_stock_chart:\n"+"\n".join(str(r) for r in cur.fetchall()))
cur.execute("select trade_date,extract(dow from trade_date),prev_close,open,close,gap_pct,trade_amount from gap_open where code='263860' and trade_date>='2026-11-09' order by 1");o.append("gap_open:\n"+"\n".join(str(r) for r in cur.fetchall()))
cur.execute("select trade_date,open,close,volume from daily_price where code='263860' and trade_date>='2026-11-09' order by 1");o.append("daily_price:\n"+"\n".join(str(r) for r in cur.fetchall()))
cur.execute("select trade_date,count(*) from daily_price where extract(dow from trade_date) in (0,6) group by 1 order by 1");o.append("weekend rows in daily_price: %s"%cur.fetchall())
cur.execute("select count(*) from gap_open where extract(dow from trade_date) in (0,6)");o.append("weekend rows in gap_open: %s"%cur.fetchone())
open("364_genians.md","w").write("\n".join(o))
