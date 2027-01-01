# -*- coding: utf-8 -*-
"""읽기 전용 검증(2027-01-01): 6종목(뷰노·소마젠·미래에셋벤처투자·아주IB투자·마크로젠·엠비디) 상태 + 기존 업종 목록."""
import os, psycopg2
CODES = ["338220", "950200", "100790", "027360", "038290", "498150"]
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
def P(*a): out.append(" ".join("" if x is None else str(x) for x in a))

P("# 6종목 상태 점검 + 기존 업종 목록")
P("\n## 등록 여부 (stocks)")
cur.execute("""select s.code, s.name, s.market, s.security_type, s.sector_krx, coalesce(so.sector_override,'-') ov, v.sector,
       s.listed_shares, s.is_active, s.first_seen, s.last_seen
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by s.code""", (CODES,))
P("code | name | market | security_type | sector_krx | override | 화면sector | listed_shares | active | first_seen | last_seen")
rows = cur.fetchall()
for r in rows: P(" | ".join(str(x) for x in r))
found = {r[0] for r in rows}
P("미등록: " + ", ".join(x for x in CODES if x not in found))

P("\n## 종목별 행수")
for CODE in CODES:
    cur.execute("""
    select (select count(*) from daily_price where code=%s),
           (select min(trade_date)::text from daily_price where code=%s),
           (select max(trade_date)::text from daily_price where code=%s),
           (select count(*) from daily_flow where code=%s),
           (select count(*) from daily_program where code=%s),
           (select count(*) from daily_metrics where code=%s),
           (select count(*) from daily_metrics where code=%s and trade_date between '2026-01-01' and '2026-12-30'),
           (select max(trade_date)::text from daily_metrics where code=%s),
           (select count(*) from signals where code=%s)
    """, (CODE,)*9)
    r = cur.fetchone()
    P(f"{CODE}: daily_price={r[0]} ({r[1]}~{r[2]}) | daily_flow={r[3]} | daily_program={r[4]} | daily_metrics(전체)={r[5]} | daily_metrics(2026)={r[6]} (max {r[7]}) | signals={r[8]}")
    cur.execute("select trade_date::text, close, change_pct, trade_amount, market_cap from daily_price where code=%s order by trade_date desc limit 1", (CODE,))
    rr = cur.fetchone()
    if rr: P("    최신 daily_price: " + " | ".join(str(x) for x in rr))
    cur.execute("select trade_date::text, rs20_pctl from daily_metrics where code=%s order by trade_date desc limit 1", (CODE,))
    rr = cur.fetchone()
    if rr: P("    최신 daily_metrics: " + " | ".join(str(x) for x in rr))
    try:
        cur.execute("select jsonb_array_length(summary_lines), updated_at::text, left(summary_text, 90) from stock_overview where code=%s", (CODE,))
        rr = cur.fetchone()
        P("    stock_overview: " + ("없음" if not rr else " | ".join(str(x) for x in rr)))
    except Exception as e:
        P("    stock_overview 오류: " + repr(e))

P("\n## sector_override 전체 목록(업종별 건수)")
cur.execute("select sector_override, count(*) from sector_override group by 1 order by 2 desc")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## sector_daily 최신일 업종 목록과 stock_count")
cur.execute("""select sector, stock_count, trade_date::text from sector_daily
where trade_date=(select max(trade_date) from sector_daily) order by stock_count desc""")
for sec, sc, d in cur.fetchall(): P(f"- {sec}: {sc} ({d})")

P("\n## v_stock_sector 전체 업종 목록(활성 STOCK)")
cur.execute("""select v.sector, count(*) from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and s.is_active group by 1 order by 2 desc""")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 기존 벤처캐피탈·투자회사 계열 종목의 업종 (이름에 인베스트/창투/벤처/투자 포함)")
cur.execute("""select s.code, s.name, s.market, s.sector_krx, coalesce(so.sector_override,'-'), v.sector, s.is_active
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.name ~ '(인베스트|창투|벤처|투자|캐피탈|파트너스)' and s.security_type='STOCK' order by v.sector, s.name""")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 금융 / 증권 업종 종목명 목록 (참고)")
for sec in ("금융", "증권"):
    cur.execute("""select s.name from stocks s join v_stock_sector v on v.code=s.code
    where s.security_type='STOCK' and s.is_active and v.sector=%s order by s.name""", (sec,))
    P(f"- {sec}: " + ", ".join(x[0] for x in cur.fetchall()))

P("\n## sector_daily 바이오 최근 8거래일")
cur.execute("select trade_date::text, stock_count from sector_daily where sector='바이오' order by trade_date desc limit 8")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 바이오 업종 종목수 (활성 STOCK, v_stock_sector) / active STOCK 전체")
cur.execute("""select count(*) from stocks s join v_stock_sector v on v.code=s.code where s.security_type='STOCK' and s.is_active and v.sector='바이오'""")
P("바이오=" + str(cur.fetchone()[0]))
cur.execute("select count(*) from stocks where security_type='STOCK' and is_active")
P("active STOCK=" + str(cur.fetchone()[0]))
cur.execute("select count(*) from stock_overview")
P("stock_overview 총 행수=" + str(cur.fetchone()[0]))
cur.execute("select max(trade_date)::text from daily_price")
P("max(daily_price.trade_date)=" + str(cur.fetchone()[0]))

open("_probe_338220_verify.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
