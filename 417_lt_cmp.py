# -*- coding: utf-8 -*-
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
cur.execute("""select q.ym,count(*),count(*) filter (where d.close is not null),
 count(*) filter (where d.close is not null and abs(d.close/q.close_raw-1)<0.001),
 count(*) filter (where d.close is not null and abs(d.close/q.close_raw-1)>=0.02)
 from lt_quarter q left join daily_price d on d.code=q.code and d.trade_date=q.price_date
 where q.ym in ('202509','202512','202603','202606','202609','202612') group by 1 order by 1""")
L.append("ym | 종목수 | 일봉있음 | 0.1%이내 일치 | 2%이상 차이")
L+=["| ".join(map(str,r)) for r in cur.fetchall()]
cur.execute("""select q.ym,s.name,q.close_raw,d.close from lt_quarter q join lt_stock s using(code) join daily_price d on d.code=q.code and d.trade_date=q.price_date
 where q.ym in ('202512','202609','202612') and abs(d.close/q.close_raw-1)>=0.02 order by q.ym limit 30""")
L+=["diff: "+str(r) for r in cur.fetchall()]
open("417.md","w",encoding="utf-8").write("\n".join(L))
