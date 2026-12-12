# -*- coding: utf-8 -*-
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor();L=[]
cur.execute("""with n as (select distinct on (code) code,close_adj p,price_date d from lt_quarter order by code,price_date desc),
b as (select code,close_adj p,price_date d from lt_quarter where ym='202112'),
dv as (select b.code,coalesce(sum(x.dps*x.adj_factor),0) s from b left join lt_div x on x.code=b.code and x.ex_date>b.d and x.ex_date<=(select d from n where n.code=b.code) group by b.code)
select s.name,s.sector,b.p,n.p,round(((n.p/b.p)-1)*100,1) px,round(((n.p+dv.s)/b.p-1)*100,1) tot from lt_stock s join b using(code) join n using(code) join dv using(code) order by tot desc""")
rows=cur.fetchall();L.append(f"5년(2021-12 기준) {len(rows)}종목")
L.append("상위 8"); L+=[str(r) for r in rows[:8]]
L.append("하위 6"); L+=[str(r) for r in rows[-6:]]
L.append("주요"); L+=[str(r) for r in rows if r[0] in ('삼성전자','SK하이닉스','삼성바이오로직스','한화','HD현대','카카오','SK텔레콤','NAVER')]
open("418.md","w",encoding="utf-8").write("\n".join(L))
