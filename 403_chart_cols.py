# -*- coding: utf-8 -*-
"""읽기 전용: v_stock_chart 컬럼 목록과 select * vs 일부 컬럼 시간·크기. 결과: 403.md"""
import os,time,psycopg2,json
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor()
L=[]
cur.execute("select column_name from information_schema.columns where table_name='v_stock_chart' order by ordinal_position")
cols=[r[0] for r in cur.fetchall()];L.append(f"- 컬럼 {len(cols)}개: {', '.join(cols)}")
def T(n,sql):
    ts=[]
    for _ in range(3):
        t=time.time();cur.execute(sql);r=cur.fetchall();ts.append(time.time()-t)
    size=len(json.dumps([list(map(str,x)) for x in r]))
    L.append(f"- {n}: {min(ts):.2f}~{max(ts):.2f}s · 약 {size/1024:.0f}KB")
for code in ("005930","000660"):
    T(f"{code} select *",f"select * from v_stock_chart where code='{code}' order by trade_date")
    T(f"{code} 10컬럼",f"select trade_date,close,high,low,volume,foreign_cum,inst_cum,individual_cum,corp_other_cum,market_cap from v_stock_chart where code='{code}' order by trade_date")
open("403.md","w",encoding="utf-8").write("\n".join(L))
