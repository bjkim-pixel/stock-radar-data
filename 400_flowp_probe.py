# -*- coding: utf-8 -*-
"""읽기 전용: v_market_flow_periods 정의·인덱스·대안 쿼리 시간. 결과: 400.md"""
import os,time,psycopg2
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor()
L=[]
def T(n,sql):
    t=time.time()
    try:cur.execute(sql);r=cur.fetchall();L.append(f"- {n}: {time.time()-t:.2f}s rows={len(r)} first={str(r[0])[:200] if r else None}")
    except Exception as e:con.rollback();L.append(f"- {n}: ERR {str(e)[:200]}")
cur.execute("select pg_get_viewdef('v_market_flow_periods'::regclass,true)");vd=cur.fetchone()[0]
L.append("## viewdef (앞 1500자)\n```\n"+vd[:1500]+"\n```")
L.append("## viewdef 길이 "+str(len(vd)))
cur.execute("select tablename,indexname,indexdef from pg_indexes where tablename in ('daily_price','daily_flow','market_daily') order by 1");
for r in cur.fetchall():L.append(f"- {r[0]} {r[1]}: {r[2][:160]}")
T("원본 뷰","select * from v_market_flow_periods")
T("dates: distinct daily_price 전체","select count(*) from (select distinct trade_date from daily_price) t")
T("dates: distinct daily_price 최근 260일","select count(*) from (select distinct trade_date from daily_price where trade_date>=current_date-260) t")
T("dates: market_daily","select count(*) from (select distinct trade_date from market_daily where index_close is not null) t")
T("daily_flow 125일 합계(대안)","""with dates as (select trade_date,row_number() over(order by trade_date desc)-1 ago from (select distinct trade_date from daily_price where trade_date>=current_date-260) t)
 select sum(foreign_net) filter (where ago<125), sum(foreign_net) filter (where ago<1) from daily_flow fl join dates d on d.trade_date=fl.trade_date where d.ago<125""")
T("v_stock_flow_periods 1종목","select * from v_stock_flow_periods where code='005930'")
open("400.md","w",encoding="utf-8").write("\n".join(L))
