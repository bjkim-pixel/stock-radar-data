# -*- coding: utf-8 -*-
"""읽기 전용 검증(2026-12-31): 미분류 9종목 등록·sector_daily 반영 최종 확인."""
import os, psycopg2

CODES = ["052400", "294570", "0039P0", "456010", "123890", "090350", "122900", "002460", "060980"]
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.set_session(readonly=True, autocommit=True)
cur = c.cursor()
out = []
def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))

P("# 미분류 9종목 업종 등록 최종 검증")
cur.execute("""
select s.code, s.name, coalesce(so.sector_override,'-'), coalesce(v.sector,'(NULL)'), so.note
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by array_position(%s::text[], s.code)
""", (CODES, CODES))
rows = cur.fetchall()
for r in rows:
    P("- " + " | ".join(str(x) for x in r))
P("채워짐: %d/9" % sum(1 for r in rows if r[3] != "(NULL)"))

cur.execute("select count(*) from stocks s left join v_stock_sector v on v.code=s.code where s.security_type='STOCK' and v.sector is null")
P("\n전체 미분류(STOCK): " + str(cur.fetchone()[0]))
cur.execute("select count(*) from stocks s left join v_stock_sector v on v.code=s.code where v.sector is null")
P("전체 security_type 무관 미분류: " + str(cur.fetchone()[0]))

P("\n## sector_daily 기간")
cur.execute("select min(trade_date)::text, max(trade_date)::text, count(distinct trade_date) from sector_daily")
P(str(cur.fetchone()))
cur.execute("select count(*) from sector_daily where trade_date between '2026-01-01' and '2026-12-30'")
P("2026 범위 행수: " + str(cur.fetchone()[0]))

P("\n## 업종별 종목수: v_stock_sector vs sector_daily 최신일(2026-12-30)")
cur.execute("""select v.sector, count(*) from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' group by 1 order by 1""")
cnt = dict(cur.fetchall())
cur.execute("""select sector, stock_count from sector_daily where trade_date=(select max(trade_date) from sector_daily) order by sector""")
sd = dict(cur.fetchall())
for sec in sorted(set(cnt) | set(sd)):
    P(f"- {sec}: v {cnt.get(sec)} | sector_daily {sd.get(sec)}")

P("\n## 신규 9종목이 속한 업종의 sector_daily 최근 이력 (종목수)")
for sec in ["IT/플랫폼", "엔터·미디어", "반도체", "금융", "화학/소재", "소비재", "건설", "지주사"]:
    cur.execute("""select trade_date::text, stock_count from sector_daily where sector=%s
                   order by trade_date desc limit 3""", (sec,))
    P(f"- {sec}: " + ", ".join(f"{d}={n}" for d, n in cur.fetchall()))

P("\n## sector_daily 2026-12-30 · 2026-01-02 건설 등 확인")
cur.execute("""select trade_date::text, sector, stock_count, rs_rank from sector_daily
where sector in ('건설','IT/플랫폼','엔터·미디어','반도체','금융','화학/소재','소비재','지주사')
and trade_date in ('2026-12-30','2026-12-29','2026-01-02') order by trade_date desc, sector""")
for r in cur.fetchall():
    P("- " + " | ".join(str(x) for x in r))

open("_probe_sector9_verify.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
