# -*- coding: utf-8 -*-
"""읽기 전용 검증(2026-12-31): 진양산업(003780) 등록·백필·업종·기업개요 확인."""
import os, psycopg2
CODE = "003780"
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
def P(*a): out.append(" ".join("" if x is None else str(x) for x in a))

P("# 진양산업(003780) 등록 검증")
P("\n## stocks / 업종")
cur.execute("""
select s.code, s.name, s.market, s.security_type, s.sector_krx, coalesce(so.sector_override,'-') ov, v.sector,
       s.listed_shares, s.is_active, s.first_seen, s.last_seen
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code=%s
""", (CODE,))
rows = cur.fetchall()
P("code | name | market | security_type | sector_krx | override | 화면sector | listed_shares | active | first_seen | last_seen")
for r in rows: P(" | ".join(str(x) for x in r))

P("\n## 시세·수급·프로그램 행수")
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
P(f"daily_price={r[0]} ({r[1]}~{r[2]}) | daily_flow={r[3]} | daily_program={r[4]} | daily_metrics(전체)={r[5]} | daily_metrics(2026)={r[6]} (max {r[7]}) | signals={r[8]}")

P("\n## 2026-12-30 최신 행")
cur.execute("select close, change_pct, trade_amount, market_cap from daily_price where code=%s and trade_date='2026-12-30'", (CODE,))
for r in cur.fetchall(): P("daily_price 12-30: close | change_pct | trade_amount | market_cap = " + " | ".join(str(x) for x in r))
cur.execute("select rs20_pctl from daily_metrics where code=%s and trade_date='2026-12-30'", (CODE,))
r = cur.fetchone(); P("daily_metrics 12-30 rs20_pctl: " + str(r))

P("\n## sector_daily 화학/소재 최근 5거래일")
cur.execute("select trade_date::text, sector, stock_count from sector_daily where sector='화학/소재' order by trade_date desc limit 5")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 업종별 v_stock_sector 종목수 vs sector_daily 최신일 stock_count")
cur.execute("""select v.sector, count(*) from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and v.sector in ('보안','바이오','화학/소재','화장품','엔터·미디어','IT/플랫폼','기계')
group by 1 order by 1""")
cnt = dict(cur.fetchall())
cur.execute("""select sector, stock_count, trade_date::text from sector_daily
where trade_date=(select max(trade_date) from sector_daily) and sector in ('보안','바이오','화학/소재','화장품','엔터·미디어','IT/플랫폼','기계')
order by sector""")
for sec, sc, d in cur.fetchall():
    P(f"- {sec}: v_stock_sector {cnt.get(sec)} vs sector_daily({d}) stock_count {sc}")

P("\n## stock_overview")
cur.execute("select code, jsonb_array_length(summary_lines), updated_at::text, left(summary_text, 80) from stock_overview where code=%s", (CODE,))
for r in cur.fetchall(): P(" | ".join(str(x) for x in r))
cur.execute("select count(*) from stock_overview")
P("stock_overview 총 행수: " + str(cur.fetchone()[0]))

P("\n## daily_price 최신일")
cur.execute("select max(trade_date)::text from daily_price")
P(str(cur.fetchone()[0]))

open("_probe_003780_verify.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
