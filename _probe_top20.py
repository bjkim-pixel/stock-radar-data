# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31): 하반기 상승률 TOP20 종목의 DB 등록 상태·업종 체계 확인."""
import os, psycopg2

CODES = ["263860","053800","051630","150900","468530","042510","092870","010640","170790","067920",
         "950200","489460","340450","052460","086040","134580","051160","054920","129920","290270"]
NAMES = ["지니언스","안랩","진양화학","파수AI","프로티나","라온시큐어","엑시콘","진양폴리","파이오링크","이글루",
         "소마젠","바이오비쥬","지씨지놈","아이크래프트","바이오톡스텍","엔키AX","지어소프트","한컴위드","대성하이텍","휴네시온"]

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))

P("# TOP20 DB 상태 점검 (read-only)")

# 1) stocks columns
cur.execute("""select column_name, data_type from information_schema.columns
               where table_schema='public' and table_name='stocks' order by ordinal_position""")
P("\n## stocks 컬럼\n" + ", ".join(f"{a}({b})" for a, b in cur.fetchall()))

# 2) table list related to sector/theme
cur.execute("""select table_name from information_schema.tables
               where table_schema='public' and (table_name like '%sector%' or table_name like '%theme%'
                 or table_name like '%override%') order by 1""")
P("\n## 관련 테이블: " + ", ".join(r[0] for r in cur.fetchall()))
cur.execute("""select table_name, column_name from information_schema.columns
               where table_schema='public' and table_name in
               ('sector_override','sector_daily','v_stock_sector','stocks') order by table_name, ordinal_position""")
P("\n## 관련 컬럼\n" + "\n".join(f"- {a}.{b}" for a, b in cur.fetchall()))

# 3) 20 codes lookup (by code AND by name fragment)
P("\n## 20개 코드 조회")
cur.execute("""
select s.code, s.name, s.market, s.security_type, s.is_active, s.sector_krx, s.sector_kis, s.sector_kis_lcls,
       so.sector_override, v.sector, s.listed_shares, s.first_seen, s.last_seen,
       (select count(*) from daily_price p where p.code=s.code) as px_rows,
       (select max(trade_date)::text from daily_price p where p.code=s.code) as px_max
from stocks s
left join sector_override so on so.code=s.code
left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by s.code
""", (CODES,))
rows = cur.fetchall()
P(f"코드 매칭 {len(rows)}건")
for r in rows:
    P("- " + " | ".join(str(x) for x in r))

P("\n## 20개 이름(부분일치) 조회")
for nm in NAMES:
    cur.execute("""select code, name, market, security_type, sector_krx from stocks where name ilike %s order by name limit 5""", (f"%{nm}%",))
    rr = cur.fetchall()
    P(f"- '{nm}': " + (" ; ".join(" | ".join(map(str, x)) for x in rr) if rr else "없음"))

# 4) sector distribution (display sector)
P("\n## 화면 업종(v_stock_sector) 분포 — STOCK 전체")
cur.execute("""select coalesce(v.sector, '(미분류)') sec, count(*)
from stocks s left join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' group by 1 order by 2 desc, 1""")
for a, b in cur.fetchall():
    P(f"- {a}: {b}")

P("\n## sector_override 보유/미보유 (STOCK)")
cur.execute("""select (so.code is not null) has_ov, count(*), count(*) filter (where s.is_active) active
from stocks s left join sector_override so on so.code=s.code
where s.security_type='STOCK' group by 1""")
for r in cur.fetchall(): P("- has_override=%s | %s | active=%s" % r)

P("\n## sector_krx 값 중복 확인용 일부 (보안/소프트웨어 관련)")
cur.execute("""select coalesce(v.sector,'-') sector, count(*) from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and (v.sector ilike '%보안%' or v.sector ilike '%소프트%' or v.sector ilike '%IT%' or v.sector ilike '%반도체%' or v.sector ilike '%바이오%' or v.sector ilike '%제약%' or v.sector ilike '%화학%')
group by 1 order by 2 desc""")
for r in cur.fetchall(): P("- %s: %s" % r)

# 5) examples: existing security/software stocks sectors
P("\n## 참고 종목 예시(보안·소프트웨어·바이오·반도체 장비 등)")
cur.execute("""select s.code, s.name, s.market, s.sector_krx, coalesce(so.sector_override,'-') ov, v.sector
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.name in ('삼성전자','SK하이닉스','NAVER','카카오','셀트리온','안랩','지니언스','이글루','파이오링크','휴네시온','한컴위드','라온시큐어','소마젠','지씨지놈','엑시콘','대성하이텍','진양화학','진양폴리')
order by s.name""")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

# 6) latest daily_price date over all
cur.execute("select max(trade_date)::text, count(distinct code) from daily_price")
P("\n## daily_price 전체 최신일/종목수: " + str(cur.fetchone()))
cur.execute("select max(trade_date)::text from daily_metrics")
P("daily_metrics 최신일: " + str(cur.fetchone()))
cur.execute("select max(trade_date)::text from sector_daily")
P("sector_daily 최신일: " + str(cur.fetchone()))

# 7) stock_overview presence for new codes
try:
    cur.execute("select code, name from stock_overview where code = any(%s)", (CODES,))
    P("\n## stock_overview 기존 보유: " + str(cur.fetchall()))
except Exception as e:
    P("\nstock_overview ERR: " + str(e))

open("_probe_top20.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
