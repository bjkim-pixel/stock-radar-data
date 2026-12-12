# -*- coding: utf-8 -*-
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
cur.execute("select code,min(trade_date),max(trade_date),count(*) from us_daily where code in ('TSM','BABA','9988.HK','0700.HK','3750.HK','300750.SZ','TCOM','NU','HDB') group by 1 order by 1")
L+=["- 해외 "+" | ".join(map(str,r)) for r in cur.fetchall()]
cur.execute("select code,min(trade_date),max(trade_date),count(*) from daily_price where code in ('005930','000660','402340') and close>0 group by 1 order by 1")
L+=["- 국내 "+" | ".join(map(str,r)) for r in cur.fetchall()]
open("412.md","w",encoding="utf-8").write("\n".join(L))
