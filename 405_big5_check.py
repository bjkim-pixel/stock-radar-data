# -*- coding: utf-8 -*-
"""읽기 전용: 대형5 최근 거래일 거래대금/거래량/종가, 지수 거래대금. 결과: 405.md"""
import os,psycopg2
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor();L=[]
def Q(t,sql):
    cur.execute(sql);L.append("## "+t);[L.append("- "+" | ".join(map(str,r))) for r in cur.fetchall()]
Q("대형5 일별","select trade_date,code,close,volume,trade_amount,source,is_partial,collected_at from daily_price where code in ('005930','005935','009150','000660','402340') and trade_date>=current_date-6 order by trade_date desc,code")
Q("지수 거래대금","select trade_date,market,index_amount from market_daily where trade_date>=current_date-6 and market in ('KOSPI','KOSDAQ') order by 1 desc,2")
open("405.md","w",encoding="utf-8").write("\n".join(L))
