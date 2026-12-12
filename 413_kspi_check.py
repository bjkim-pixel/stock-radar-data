# -*- coding: utf-8 -*-
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
cur.execute("select code,name,exchange from us_master where code='KSPI'");L+=["- master "+str(cur.fetchall())]
cur.execute("select min(trade_date),max(trade_date),count(*) from us_daily where code='KSPI'");L+=["- daily "+str(cur.fetchall())]
cur.execute("select trade_date,close,volume from us_daily where code='KSPI' order by trade_date desc limit 3");L+=["- last "+str(cur.fetchall())]
open("413.md","w",encoding="utf-8").write("\n".join(L))
