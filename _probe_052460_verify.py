# -*- coding: utf-8 -*-
"""일회성(2026-12-31): 아이크래프트(052460) 업종 보정·compute 반영 검증. 실행 뒤 repo에서 제거."""
import os, psycopg2

CODE = "052460"
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
cur = c.cursor()
out = []


def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))


def fmt(row):
    return " | ".join("" if x is None else str(x) for x in row)


P("## 1) sector_override / v_stock_sector")
cur.execute("""select s.code, s.name, s.market, s.security_type, s.sector_krx,
                      so.sector_override, so.note, v.sector
               from stocks s left join sector_override so on so.code = s.code
               left join v_stock_sector v on v.code = s.code where s.code = %s""", (CODE,))
r = cur.fetchone()
P("code | name | market | security_type | sector_krx | sector_override | note | v.sector")
P(fmt(r))
P("v_stock_sector == IT/플랫폼 ? %s" % ("예" if r[7] == "IT/플랫폼" else "아니오(" + str(r[7]) + ")"))

cur.execute("select count(*) from sector_override")
P("sector_override 총 행수: %s" % cur.fetchone()[0])
cur.execute("select count(*) from sector_override where sector_override = '기계'")
P("sector_override 업종 '기계' 행수: %s" % cur.fetchone()[0])

P("\n## 2) sector_daily 2026-12-30 (기계 / IT/플랫폼)")
cur.execute("""select trade_date, sector, market, stock_count, rs_rank, rs5_rank
               from sector_daily where trade_date = '2026-12-30' and sector in ('기계','IT/플랫폼')
               order by sector, market""")
for row in cur.fetchall():
    P(" - " + fmt(row))

P("\n## 3) sector_daily 기간·최근 5거래일 종목수")
cur.execute("""select min(trade_date), max(trade_date), count(distinct trade_date), count(*)
               from sector_daily where trade_date between '2026-01-01' and '2026-12-30'""")
P("2026 범위: min | max | 거래일수 | 행수 = " + fmt(cur.fetchone()))
cur.execute("""select trade_date, sector, stock_count from sector_daily
               where trade_date in (select distinct trade_date from sector_daily
                                    where trade_date <= '2026-12-30' order by trade_date desc limit 5)
                 and sector in ('기계','IT/플랫폼') and market = 'ALL'
               order by trade_date desc, sector""")
for row in cur.fetchall():
    P(" - " + fmt(row))

P("\n## 4) 2026-12-30 업종별 sector_daily vs v_stock_sector(STOCK) 종목수")
cur.execute("""with vs as (
                 select v.sector, count(*) n from stocks s join v_stock_sector v on v.code = s.code
                 where s.security_type = 'STOCK' group by 1),
               sd as (
                 select sector, stock_count from sector_daily
                 where trade_date = '2026-12-30' and market = 'ALL')
               select coalesce(sd.sector, vs.sector) sector, coalesce(vs.n,0) vs_cnt, coalesce(sd.stock_count,-1) sd_cnt
               from vs full join sd on sd.sector = vs.sector
               where coalesce(vs.n,0) <> coalesce(sd.stock_count,-1)
               order by 1""")
mis = cur.fetchall()
P("불일치 업종 수: %d" % len(mis))
for row in mis:
    P(" - sector | v_stock_sector(STOCK) | sector_daily(12-30) = " + fmt(row))

cur.execute("""select sector, stock_count from sector_daily
               where trade_date = '2026-12-30' and market = 'ALL' and sector in ('기계','IT/플랫폼') order by sector""")
for row in cur.fetchall():
    P(" 12-30 " + fmt(row))

P("\n## 5) 052460 일별 시세(최근 3일) — 집계 포함 여부 확인용")
cur.execute("""select trade_date, close, change_pct from daily_price
               where code = %s and trade_date <= '2026-12-30' order by trade_date desc limit 3""", (CODE,))
for row in cur.fetchall():
    P(" - " + fmt(row))

open("_probe_052460_verify.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
