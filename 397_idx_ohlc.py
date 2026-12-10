# -*- coding: utf-8 -*-
"""읽기 전용: market_daily 컬럼/OHLC 결측 점검. 결과: 397.md"""
import os, psycopg2, psycopg2.extras
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L=[]
def P(*a): L.append(" ".join(str(x) for x in a))
def q(sql):
    cur.execute(sql); return cur.fetchall()
P("## market_daily 컬럼")
for x in q("select column_name,data_type from information_schema.columns where table_name='market_daily' order by ordinal_position"): P(x["column_name"],x["data_type"])
cols=[x["column_name"] for x in q("select column_name from information_schema.columns where table_name='market_daily'")]
has=[c for c in ("index_open","index_high","index_low") if c in cols]
P("\nOHLC 컬럼 존재:",has)
if has:
    sel=", ".join(f"count(*) filter (where {c} is null) null_{c}" for c in has)
    for x in q(f"select market,count(*) n,min(trade_date) d0,max(trade_date) d1,{sel} from market_daily where index_close is not null group by market"): P(dict(x))
    for x in q(f"select trade_date,market,index_open,index_high,index_low,index_close from market_daily where market='KOSPI' and index_close is not null order by trade_date desc limit 5"): P(dict(x))
open("397.md","w",encoding="utf-8").write("\n".join(L))
