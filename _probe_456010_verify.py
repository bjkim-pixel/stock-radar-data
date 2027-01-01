# -*- coding: utf-8 -*-
"""일회성(2027-01-01): 아이씨티케이(456010) 업종 보안 보정 후 검증. 실행 뒤 repo에서 제거."""
import os, psycopg2

CODE = "456010"
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
cur = c.cursor()
out = []


def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))


def fmt(row):
    return " | ".join("" if x is None else str(x) for x in row)


cur.execute("""
select s.code, s.name, s.market, s.security_type, s.is_active, so.sector_override, so.note, v.sector
from stocks s
left join sector_override so on so.code = s.code
left join v_stock_sector v on v.code = s.code
where s.code = %s
""", (CODE,))
P("## v_stock_sector 확인")
P("code | name | market | security_type | is_active | sector_override | note | v.sector")
P(fmt(cur.fetchone()))

cur.execute("""select trade_date, sector, market, stock_count, avg_change_pct, total_amount, rs20, rs_rank
               from sector_daily
               where trade_date = '2026-12-30' and sector in ('반도체', '보안')
               order by sector, market""")
P("\n## sector_daily 2026-12-30 (반도체 / 보안)")
for row in cur.fetchall():
    P(" - " + fmt(row))

cur.execute("select count(*), min(trade_date), max(trade_date), count(distinct trade_date) from sector_daily where trade_date between '2026-01-01' and '2026-12-30'")
P(f"\nsector_daily 2026 범위: rows | min | max | 거래일수 = {fmt(cur.fetchone())}")

P("\n## 최근 5거래일 sector_daily (반도체 / 보안)")
cur.execute("""select trade_date, sector, stock_count from sector_daily
               where sector in ('반도체','보안') and market = 'ALL'
                 and trade_date in (select distinct trade_date from sector_daily where trade_date <= '2026-12-30' order by trade_date desc limit 5)
               order by trade_date desc, sector""")
for row in cur.fetchall():
    P(" - " + fmt(row))

P("\n## 2026-12-30 업종별 sector_daily 종목수 전체")
cur.execute("select sector, stock_count from sector_daily where trade_date = '2026-12-30' and market = 'ALL' order by stock_count desc, sector")
for row in cur.fetchall():
    P(" - " + fmt(row))

P("\n## v_stock_sector(STOCK·활성) vs sector_daily(2026-12-30) 종목수 대조")
cur.execute("""select coalesce(v.sector,'(null)') sec, count(*) 
               from stocks s join v_stock_sector v on v.code = s.code
               where s.security_type='STOCK' and s.is_active group by 1 order by 2 desc""")
vs = dict(cur.fetchall())
cur.execute("select sector, stock_count from sector_daily where trade_date='2026-12-30' and market='ALL'")
sd = dict(cur.fetchall())
for sec in sorted(set(vs) | set(sd)):
    if vs.get(sec, 0) != sd.get(sec, 0):
        P(f" - 차이: {sec} v_stock_sector={vs.get(sec,0)} sector_daily={sd.get(sec,0)}")
P(f" - 대조 완료: v_stock_sector 업종 {len(vs)}개 / sector_daily 업종 {len(sd)}개, 차이 {sum(1 for s in set(vs)|set(sd) if vs.get(s,0)!=sd.get(s,0))}건")

cur.execute("""select count(*) from daily_price where code=%s""", (CODE,))
P(f"\ndaily_price 456010: {cur.fetchone()[0]}행")
cur.execute("""select count(*), max(trade_date) from daily_metrics where code=%s""", (CODE,))
P(f"daily_metrics 456010: count | max(trade_date) = {fmt(cur.fetchone())}")
cur.execute("""select count(*), max(updated_at) from stock_overview where code=%s""", (CODE,))
P(f"stock_overview 456010: count | max(updated_at) = {fmt(cur.fetchone())}")

cur.execute("""select trade_date, close, change_pct from daily_price where code=%s order by trade_date desc limit 2""", (CODE,))
P("daily_price 최근 2행: " + "; ".join(fmt(r) for r in cur.fetchall()))

# 456010 반도체/보안 외 다른 업종 이동 흔적 확인: 12-30 기준 보안 소속 14종목 목록
cur.execute("""select string_agg(s.name || '(' || s.code || ',' || coalesce(dp.close::text,'-') || ')', ', ' order by s.name)
               from stocks s join v_stock_sector v on v.code=s.code
               left join daily_price dp on dp.code=s.code and dp.trade_date='2026-12-30'
               where s.security_type='STOCK' and s.is_active and v.sector='보안'""")
P("보안 활성 STOCK 14종목(12-30 종가): " + str(cur.fetchone()[0]))

report = "\n".join(out)
print(report)
with open("_probe_456010_verify.md", "w", encoding="utf-8") as f:
    f.write(report + "\n")
