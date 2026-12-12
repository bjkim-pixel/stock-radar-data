# -*- coding: utf-8 -*-
"""NU·HDB 등록/백필 확인 + 홍콩 9961 등록 여부(있으면 us_top_asia 행만 삭제). 결과: 411.md"""
import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor();L=[]
cur.execute("select count(*) from us_top_asia where code in ('9961.HK','09961.HK')");n=cur.fetchone()[0]
cur.execute("select code,sym from us_top_asia where excd='HKS' and (sym like '%9961')");L.append(f"- 9961 등록행 {cur.fetchall()}")
cur.execute("delete from us_top_asia where excd='HKS' and sym in ('9961','09961')");L.append(f"- us_top_asia 9961 삭제 {cur.rowcount}행")
cur.execute("select count(*) from us_master where code like '9961%'");L.append(f"- us_master 9961 {cur.fetchone()[0]}행")
cur.execute("select code,name_ko,name_en,kis_excd from us_master where code in ('NU','HDB','TCOM')");L+=["- "+" | ".join(map(str,r)) for r in cur.fetchall()]
cur.execute("select code,count(*),min(trade_date),max(trade_date),max(close) from us_daily where code in ('NU','HDB') group by 1");L+=["- 일봉 "+" | ".join(map(str,r)) for r in cur.fetchall()]
open("411.md","w",encoding="utf-8").write("\n".join(L))
