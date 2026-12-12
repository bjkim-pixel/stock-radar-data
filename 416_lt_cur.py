# -*- coding: utf-8 -*-
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
cur.execute("select ym,price_date,close_adj,close_raw from lt_quarter where code='005930' and ym>='202609' order by ym");L+=[str(r) for r in cur.fetchall()]
cur.execute("select trade_date,close,volume from daily_price where code='005930' order by trade_date desc limit 5");L+=[str(r) for r in cur.fetchall()]
cur.execute("select code,price_date,close_adj from lt_quarter where ym='202612' and price_date<>(select max(price_date) from lt_quarter where ym='202612') limit 5");L+=["other:"+str(r) for r in cur.fetchall()]
open("416.md","w",encoding="utf-8").write("\n".join(L))
