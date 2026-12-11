# -*- coding: utf-8 -*-
"""읽기 전용: 최근 거래일별 거래대금 500억 이상 종목 수(=거래대금 순위 몇 위까지) — 등록 종목(daily_price) 기준. 결과: amt348.md"""
import os, psycopg2, psycopg2.extras
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("""select trade_date::text d, count(*) n,
 count(*) filter (where trade_amount>=1000e8) c1000, count(*) filter (where trade_amount>=500e8) c500,
 count(*) filter (where trade_amount>=300e8) c300, count(*) filter (where trade_amount>=100e8) c100
 from daily_price where trade_date>=current_date-45 and trade_amount is not null group by 1 order by 1 desc limit 25""")
L=["# 거래대금 기준별 종목 수(등록 종목 DB)","| 날짜 | 종목수 | 1000억↑ | 500억↑ | 300억↑ | 100억↑ |","|---|---|---|---|---|---|"]
for r in cur.fetchall(): L.append(f"| {r['d']} | {r['n']} | {r['c1000']} | {r['c500']} | {r['c300']} | {r['c100']} |")
open("amt348.md","w",encoding="utf-8").write("\n".join(L))
