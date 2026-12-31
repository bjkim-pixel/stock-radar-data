# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31) 3차: 화장품·소비재·2차전지 등 나머지 업종 목록."""
import os, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
cur.execute("""select coalesce(v.sector,'(미분류)') sec, string_agg(s.name || '(' || s.code || ')', ', ' order by s.name)
from stocks s left join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and coalesce(v.sector,'') in ('화장품','소비재','2차전지','전력/에너지','금융','지주사')
group by 1 order by 1""")
for a,b in cur.fetchall(): out.append(f"### {a}\n{b}\n")
# 아이크래프트 상세
cur.execute("""select s.code,s.name,s.market,s.sector_krx,so.sector_override,so.note,s.sector_kis,s.first_seen
from stocks s left join sector_override so on so.code=s.code where s.code='052460'""")
out.append("아이크래프트: " + str(cur.fetchall()))
# note patterns for override rows
cur.execute("select count(*) filter (where note like '수동매핑%'), count(*) from sector_override")
out.append("sector_override note 수동매핑 수/전체: " + str(cur.fetchone()))
open("_probe_top20c.md","w",encoding="utf-8").write("\n".join(out)+"\n")
print("\n".join(out))
