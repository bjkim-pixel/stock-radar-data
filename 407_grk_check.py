# -*- coding: utf-8 -*-
import os,psycopg2
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor();L=[]
cur.execute("select trade_date,count(*),count(*) filter(where volume>0),count(*) filter(where is_partial) from daily_price where trade_date>=current_date-1 group by 1 order by 1")
L+=["- dp "+" | ".join(map(str,r)) for r in cur.fetchall()]
cur.execute("select mkt,kind,code,name,last_date,close,r1 from v_global_ret where code in ('950160','437730') or (mkt='KR' and kind='ETF' and code='069500')")
L+=["- "+" | ".join(map(str,r)) for r in cur.fetchall()]
cur.execute("select mkt,kind,max(last_date) from v_global_ret group by 1,2 order by 1,2");L+=["- "+" | ".join(map(str,r)) for r in cur.fetchall()]
open("407.md","w",encoding="utf-8").write("\n".join(L))
