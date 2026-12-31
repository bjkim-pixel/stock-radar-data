# -*- coding: utf-8 -*-
"""읽기 전용 검증(2026-12-31): TOP20 종목 등록·백필·업종 최종 확인."""
import os, psycopg2
CODES = ["263860","053800","051630","150900","468530","042510","092870","010640","170790","067920",
         "950200","489460","340450","052460","086040","134580","051160","054920","129920","290270"]
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
def P(*a): out.append(" ".join("" if x is None else str(x) for x in a))

P("# TOP20 최종 검증")
P("\n## 종목별 상태")
cur.execute("""
select s.code, s.name, s.market, s.sector_krx, coalesce(so.sector_override,'-') ov, v.sector,
       s.listed_shares, s.is_active, s.first_seen, s.last_seen,
       (select count(*) from daily_price p where p.code=s.code) px,
       (select min(trade_date)::text from daily_price p where p.code=s.code) px_min,
       (select max(trade_date)::text from daily_price p where p.code=s.code) px_max,
       (select count(*) from daily_flow p where p.code=s.code) fl,
       (select count(*) from daily_program p where p.code=s.code) pg,
       (select count(*) from daily_metrics m where m.code=s.code) mt,
       (select count(*) from signals g where g.code=s.code) sg,
       (select count(*) from stock_overview o where o.code=s.code) ovw
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by array_position(%s::text[], s.code)
""", (CODES, CODES))
rows = cur.fetchall()
P("code | name | market | sector_krx | override | 화면sector | listed_shares | active | first_seen | last_seen | px | px_min | px_max | flow | program | metrics | signals | overview")
for r in rows: P(" | ".join(str(x) for x in r))
P(f"\n총 {len(rows)}/20")

P("\n## 2026-12-30 종가·등락률·거래대금")
cur.execute("""select code, close, change_pct, trade_amount, market_cap from daily_price
where code = any(%s) and trade_date='2026-12-30' order by array_position(%s::text[], code)""", (CODES, CODES))
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 참고: 최근 추가 종목(한컴위드·지니언스·라온시큐어·에이치브이엠) 같은 지표")
cur.execute("""
select s.code, s.name, s.sector_krx, coalesce(so.sector_override,'-') ov, v.sector,
 (select count(*) from daily_price p where p.code=s.code) px,
 (select count(*) from daily_metrics m where m.code=s.code) mt,
 (select count(*) from signals g where g.code=s.code) sg
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code in ('054920','263860','042510','295310','150900','053800','052460','092870','468530') order by s.name""")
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

P("\n## daily_metrics 최신일·신규 12종목 2026-12-30 metric 존재?")
cur.execute("""select count(*) from daily_metrics where trade_date='2026-12-30' and code = any(%s)""", (CODES,))
P("TOP20 중 12-30 daily_metrics 행: " + str(cur.fetchone()))
cur.execute("select max(trade_date)::text from daily_price")
P("daily_price 전체 최신일: " + str(cur.fetchone()))

P("\n## 미분류(v.sector null) STOCK 수")
cur.execute("""select count(*) from stocks s left join v_stock_sector v on v.code=s.code where s.security_type='STOCK' and v.sector is null""")
P(str(cur.fetchone()))

open("_probe_top20_verify.md","w",encoding="utf-8").write("\n".join(out)+"\n")
print("\n".join(out))
