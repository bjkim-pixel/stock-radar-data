# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31) 2차: 업종 체계 참고용 목록·최근 신규 종목 처리 관례."""
import os, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
def P(*a): out.append(" ".join("" if x is None else str(x) for x in a))

P("## 화면 업종별 종목 목록 (보안·IT/플랫폼·기계·화학/소재·바이오·엔터·미디어·통신)")
cur.execute("""select coalesce(v.sector,'(미분류)') sec, string_agg(s.name || '(' || s.code || ')', ', ' order by s.name)
from stocks s left join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and coalesce(v.sector,'') in ('보안','IT/플랫폼','기계','화학/소재','바이오','엔터·미디어','통신','(미분류)')
group by 1 order by 1""")
for a,b in cur.fetchall(): P(f"\n### {a}\n{b}")

P("\n## 미분류(9) 상세")
cur.execute("""select s.code, s.name, s.market, s.sector_krx, s.sector_kis, s.sector_kis_lcls, s.first_seen
from stocks s left join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and v.sector is null order by s.first_seen desc""")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 최근 first_seen 상위 30종목 (2026-10 이후)")
cur.execute("""select s.code, s.name, s.market, s.sector_krx, so.sector_override, s.sector_kis, s.sector_kis_lcls, s.first_seen,
 (select count(*) from daily_price p where p.code=s.code) px, (select max(trade_date)::text from daily_price p where p.code=s.code) mx
from stocks s left join sector_override so on so.code=s.code
where s.security_type='STOCK' and s.first_seen >= '2026-10-01' order by s.first_seen desc, s.code limit 40""")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 295310 에이치브이엠 등 참고")
cur.execute("""select s.code,s.name,s.market,s.sector_krx,so.sector_override,s.sector_kis,s.sector_kis_lcls,s.first_seen
from stocks s left join sector_override so on so.code=s.code where s.code in ('295310')""")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## stock_overview 컬럼")
cur.execute("""select column_name from information_schema.columns where table_schema='public' and table_name='stock_overview' order by ordinal_position""")
P(", ".join(r[0] for r in cur.fetchall()))
try:
    cur.execute("select code from stock_overview where code = any(%s)", (["263860","053800","051630","150900","468530","042510","092870","010640","170790","067920","950200","489460","340450","052460","086040","134580","051160","054920","129920","290270"],))
    P("stock_overview 보유 코드: " + str([r[0] for r in cur.fetchall()]))
except Exception as e: P("ov ERR " + str(e))

P("\n## sector_override.note 예시(최근)")
cur.execute("select code, sector_override, note, created_at::text from sector_override order by created_at desc limit 15")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

open("_probe_top20b.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
