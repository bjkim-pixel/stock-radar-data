# -*- coding: utf-8 -*-
# 장기 투자 목록에서 한화(000880)·한화솔루션(009830) 제외 + lt_* 데이터 삭제 (사용자 요청 2026-12-12). 기존 daily_price 등은 건드리지 않음
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor();L=[]
for t in ("lt_div","lt_quarter","lt_stock"):
    cur.execute(f"delete from {t} where code in ('000880','009830')");L.append(f"- {t} 삭제 {cur.rowcount}행")
cur.execute("select count(*) from lt_stock");L.append(f"- lt_stock 남은 종목 {cur.fetchone()[0]}")
cur.execute("select count(*) from lt_quarter where code in ('000880','009830')");L.append(f"- 잔여 lt_quarter {cur.fetchone()[0]}")
open("420.md","w",encoding="utf-8").write("\n".join(L))
