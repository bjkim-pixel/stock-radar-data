# -*- coding: utf-8 -*-
"""읽기 전용: 12/11 장중 행 현황, 티슈진·삼현 최근 행, etf_daily 최신. 결과: 406.md"""
import os,psycopg2
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor();L=[]
def Q(t,sql):
    try:
        cur.execute(sql);L.append("## "+t);[L.append("- "+" | ".join(map(str,r))) for r in cur.fetchall()]
    except Exception as e: con.rollback();L.append(f"## {t}\n- 오류 {e}")
Q("daily_price 최근 3일: 행, vol>0, partial, source, 최소/최대 수집","select trade_date,count(*),count(*) filter(where volume>0),count(*) filter(where is_partial),string_agg(distinct source,','),min(collected_at),max(collected_at) from daily_price where trade_date>=current_date-2 group by 1 order by 1")
Q("티슈진·삼현","select code,trade_date,close,volume,trade_amount,is_partial,source,collected_at from daily_price where code in ('950160','437730') and trade_date>=current_date-3 order by code,trade_date")
Q("12/11 행 표본(vol>0)","select code,close,volume,is_partial,source,collected_at from daily_price where trade_date=current_date and volume>0 order by collected_at desc limit 8")
Q("etf_daily 최근","select trade_date,count(*),count(*) filter(where volume>0),max(collected_at) from etf_daily where trade_date>=current_date-2 group by 1 order by 1")
Q("ingest_log 오늘","select job,trade_date,status,row_count,created_at,left(message,120) from ingest_log where created_at>=now()-interval '10 hours' order by created_at desc limit 25")
open("406.md","w",encoding="utf-8").write("\n".join(L))
