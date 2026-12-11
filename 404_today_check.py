# -*- coding: utf-8 -*-
"""읽기 전용: 12/10 거래대금 보존, 최근 거래일 수집 현황, 수급 캐시 갱신 여부. 결과: 404.md"""
import os,time,psycopg2
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor()
L=[]
def Q(t,sql):
    try:
        cur.execute(sql);rows=cur.fetchall();L.append(f"## {t}");[L.append("- "+" | ".join(map(str,r))) for r in rows]
    except Exception as e:
        con.rollback();L.append(f"## {t}\n- 오류 {e}")
Q("최근 6거래일 daily_price (행수, 거래대금>0, 종가>0, 마지막 수집시각)","""select trade_date,count(*),count(*) filter(where trade_amount>0),count(*) filter(where close>0),max(collected_at)
from daily_price where trade_date>=current_date-9 group by 1 order by 1 desc""")
Q("최근 6일 daily_flow 행수","select trade_date,count(*),max(collected_at) from daily_flow where trade_date>=current_date-9 group by 1 order by 1 desc")
Q("수급 캐시 갱신","select count(*),max(refreshed_at) from market_flow_periods_cache") 
t=time.time();cur.execute("select count(*) from v_market_flow_periods");n=cur.fetchone()[0];L.append(f"## v_market_flow_periods\n- {n}행 {time.time()-t:.2f}s")
Q("market_daily 최근","select trade_date,market,index_close,index_open,total_amount from market_daily where trade_date>=current_date-5 order by 1 desc,2")
open("404.md","w",encoding="utf-8").write("\n".join(L))
