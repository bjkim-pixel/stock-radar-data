# -*- coding: utf-8 -*-
"""읽기 전용: 화면이 쓰는 주요 뷰 조회 시간 측정. 결과: 399.md"""
import os, time, psycopg2
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor()
L=[]
def T(name,sql):
    t=time.time()
    try: cur.execute(sql);n=len(cur.fetchall());L.append(f"- {name}: {time.time()-t:.2f}s ({n}행)")
    except Exception as e: con.rollback();L.append(f"- {name}: 오류 {str(e)[:100]}")
T("v_market_overview 전체(select 4컬럼)","select trade_date,foreign_cum,inst_cum,individual_cum,corp_other_cum from v_market_overview order by trade_date")
T("v_market_amount_real 전체","select * from v_market_amount_real order by trade_date")
T("v_kospi_flow_daily 전체","select * from v_kospi_flow_daily order by trade_date")
T("v_kospi_flow_daily 최근200일","select * from v_kospi_flow_daily where trade_date>=current_date-200 order by trade_date")
T("v_market_flow_periods","select * from v_market_flow_periods")
T("v_stock_chart 005930 select *","select * from v_stock_chart where code='005930' order by trade_date")
T("market_daily KOSPI","select trade_date,index_close,index_open,index_high,index_low from market_daily where market='KOSPI' order by trade_date")
T("market_daily 최신 1행","select trade_date from market_daily where index_close is not null order by trade_date desc limit 1")
open("399.md","w",encoding="utf-8").write("\n".join(L))
