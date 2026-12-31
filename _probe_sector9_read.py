# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31): 미분류 9종목과 기존 업종 체계 확인."""
import os, psycopg2

CODES = ["052400", "294570", "0039P0", "456010", "123890", "090350", "122900", "002460", "060980"]

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.set_session(readonly=True, autocommit=True)
cur = c.cursor()
out = []
def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))

P("# 미분류 9종목 업종 점검 (read-only)")

P("\n## 화면 업종(v_stock_sector)별 종목수 — STOCK 전체")
cur.execute("""
select coalesce(v.sector,'(미분류)') sec, count(*)
from stocks s left join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' group by 1 order by 2 desc, 1
""")
for a, b in cur.fetchall():
    P(f"- {a}: {b}")

P("\n## v_stock_sector 정의")
cur.execute("""select pg_get_viewdef('v_stock_sector'::regclass, true)""")
P(cur.fetchone()[0])

P("\n## sector_override 구조·행수")
cur.execute("""select column_name, data_type from information_schema.columns
where table_schema='public' and table_name='sector_override' order by ordinal_position""")
P(", ".join(f"{a}({b})" for a, b in cur.fetchall()))
cur.execute("select count(*), count(*) filter (where note is not null) from sector_override")
P("rows, note_not_null: " + str(cur.fetchone()))
cur.execute("select code, sector_override, note, created_at::text from sector_override order by created_at desc nulls last limit 20")
for r in cur.fetchall():
    P("- " + " | ".join(str(x) for x in r))
cur.execute("select distinct note from sector_override limit 40")
P("\nnote 예시: " + " / ".join(str(r[0]) for r in cur.fetchall()))

P("\n## 9종목 현재 상태")
cur.execute("""
select s.code, s.name, s.market, s.sector_krx, s.sector_kis, s.sector_kis_lcls,
       coalesce(so.sector_override,'-') ov, coalesce(v.sector,'(NULL)') vsector, s.is_active, s.first_seen,
       s.listed_shares
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by array_position(%s::text[], s.code)
""", (CODES, CODES))
for r in cur.fetchall():
    P("- " + " | ".join(str(x) for x in r))

P("\n## 9종목 daily_price 최근")
cur.execute("""select code, max(trade_date)::text, count(*) from daily_price where code = any(%s) group by code""", (CODES,))
for r in cur.fetchall():
    P("- " + " | ".join(str(x) for x in r))

P("\n## stock_overview 컬럼")
cur.execute("""select column_name from information_schema.columns where table_schema='public' and table_name='stock_overview' order by ordinal_position""")
P(", ".join(r[0] for r in cur.fetchall()))
try:
    cur.execute("select * from stock_overview where code = any(%s)", (CODES,))
    desc = [d[0] for d in cur.description]
    rows = cur.fetchall()
    P(f"stock_overview 매칭 {len(rows)}건, 컬럼 {desc}")
    for r in rows:
        P("- " + " | ".join(str(x).replace("\n", " ")[:300] for x in r))
except Exception as e:
    P("stock_overview ERR " + str(e))

P("\n## 업종별 종목 예시 (참고: 유사 업종 판단용)")
cur.execute("""
select v.sector, string_agg(s.name || '(' || s.code || ')', ', ' order by s.name)
from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and v.sector in
 ('보안','IT/플랫폼','기계','화학/소재','바이오','엔터·미디어','통신','소비재','금융','지주사','건설','부동산','유통','물류','전력/에너지','2차전지','화장품','의료기기','게임','반도체','소프트웨어','SaaS')
group by 1 order by 1
""")
for a, b in cur.fetchall():
    P(f"\n### {a}\n{b}")

P("\n## 전체 미분류 수 (STOCK)")
cur.execute("""select count(*) from stocks s left join v_stock_sector v on v.code=s.code where s.security_type='STOCK' and v.sector is null""")
P(str(cur.fetchone()))
cur.execute("""select count(*) from stocks s left join v_stock_sector v on v.code=s.code where v.sector is null""")
P("전체 security_type 무관 미분류: " + str(cur.fetchone()))

P("\n## sector_daily 최신일 및 종목수")
cur.execute("select max(trade_date)::text from sector_daily")
P("max trade_date: " + str(cur.fetchone()))
cur.execute("""select sector, stock_count from sector_daily where trade_date=(select max(trade_date) from sector_daily) order by stock_count desc""")
for r in cur.fetchall():
    P("- " + " | ".join(str(x) for x in r))

open("_probe_sector9_read.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
