# -*- coding: utf-8 -*-
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
cur.execute("""select trade_date,close,volume,round((close::numeric/lag(close) over(order by trade_date)-1)*100,2) chg from daily_price where code='207940' and trade_date between '2025-10-10' and '2025-12-05' order by trade_date""")
L+=[str(r) for r in cur.fetchall()]
cur.execute("select code,name,min(trade_date),max(trade_date),count(*) from daily_price d join stocks s using(code) where code in ('207940') group by 1,2" ) if False else None
cur.execute("select trade_date,close from daily_price where code='207940' and trade_date between '2025-09-01' and '2025-10-09' order by trade_date desc limit 3");L.append("before:"+str(cur.fetchall()))
cur.execute("select code,trade_date,close,volume from daily_price where code in (select code from lt_stock where name='삼성에피스홀딩스') order by trade_date limit 5");L.append("epis:"+str(cur.fetchall()))
open("422.md","w",encoding="utf-8").write("\n".join(L))
