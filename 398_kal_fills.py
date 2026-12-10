# -*- coding: utf-8 -*-
"""읽기 전용: 대한항공(003490) 가상매매 체결·주문·보유 점검. 결과: 398.md"""
import os, psycopg2, psycopg2.extras
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L=[]
def P(*a): L.append(" ".join(str(x) for x in a))
cur.execute("select table_name from information_schema.tables where table_name like 'paper%' order by 1");P("tables",[r["table_name"] for r in cur.fetchall()])
for t in ("paper_fills","paper_orders","paper_positions"):
    try:
        cur.execute(f"select column_name from information_schema.columns where table_name='{t}' order by ordinal_position");P(t,[r["column_name"] for r in cur.fetchall()])
    except Exception as e: con.rollback();P(t,"err",e)
try:
    cur.execute("select * from paper_fills where code='003490' order by ts");
    for r in cur.fetchall(): P({k:v for k,v in r.items() if k not in ('raw',)})
except Exception as e: con.rollback();P("fills err",e)
try:
    cur.execute("select * from paper_positions where code='003490'");
    for r in cur.fetchall(): P("POS",dict(r))
except Exception as e: con.rollback();P("pos err",e)
try:
    cur.execute("select * from paper_orders where code='003490' order by ts");
    for r in cur.fetchall(): P("ORD",{k:v for k,v in r.items() if k not in ('raw',)})
except Exception as e: con.rollback();P("ord err",e)
open("398.md","w",encoding="utf-8").write("\n".join(L))
