# -*- coding: utf-8 -*-
"""읽기 전용 검증(2027-01-01): 6종목(뷰노·소마젠·미래에셋벤처투자·아주IB투자·마크로젠·엠비디) 등록·업종·백필·메트릭·기업개요 확인."""
import os, psycopg2
CODES = ["338220", "950200", "100790", "027360", "038290", "498150"]
NAMES = {"338220": "뷰노", "950200": "소마젠", "100790": "미래에셋벤처투자", "027360": "아주IB투자", "038290": "마크로젠", "498150": "엠비디"}
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
def P(*a): out.append(" ".join("" if x is None else str(x) for x in a))

P("# 6종목 최종 검증 (2027-01-01)")
P("\n## 1) stocks / 업종")
cur.execute("""select s.code, s.name, s.market, s.security_type, s.sector_krx, coalesce(so.sector_override,'-') ov, v.sector,
       s.listed_shares, s.is_active, s.first_seen, s.last_seen
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by s.code""", (CODES,))
P("code | name | market | security_type | sector_krx | override | 화면sector | listed_shares | active | first_seen | last_seen")
for r in cur.fetchall(): P(" | ".join(str(x) for x in r))

P("\n## 2) 종목별 행수·최신값·기업개요")
for CODE in CODES:
    cur.execute("""
    select (select count(*) from daily_price where code=%s),
           (select min(trade_date)::text from daily_price where code=%s),
           (select max(trade_date)::text from daily_price where code=%s),
           (select count(*) from daily_flow where code=%s),
           (select min(trade_date)::text from daily_flow where code=%s),
           (select max(trade_date)::text from daily_flow where code=%s),
           (select count(*) from daily_program where code=%s),
           (select min(trade_date)::text from daily_program where code=%s),
           (select max(trade_date)::text from daily_program where code=%s)
    """, (CODE,)*9)
    r = cur.fetchone()
    P(f"\n### {CODE} {NAMES[CODE]}")
    P(f"- daily_price={r[0]} ({r[1]}~{r[2]}) | daily_flow={r[3]} ({r[4]}~{r[5]}) | daily_program={r[6]} ({r[7]}~{r[8]})")
    cur.execute("""
    select (select count(*) from daily_metrics where code=%s),
           (select count(*) from daily_metrics where code=%s and trade_date between '2026-01-01' and '2026-12-30'),
           (select min(trade_date)::text from daily_metrics where code=%s),
           (select max(trade_date)::text from daily_metrics where code=%s),
           (select count(*) from signals where code=%s)
    """, (CODE,)*5)
    r = cur.fetchone()
    P(f"- daily_metrics(전체)={r[0]} | daily_metrics(2026)={r[1]} | 범위 {r[2]}~{r[3]} | signals={r[4]}")
    cur.execute("select trade_date::text, close, change_pct, trade_amount, market_cap from daily_price where code=%s order by trade_date desc limit 1", (CODE,))
    rr = cur.fetchone()
    if rr: P("- 최신 daily_price(거래일|종가|등락률|거래대금|시총): " + " | ".join(str(x) for x in rr))
    cur.execute("select trade_date::text, rs20_pctl from daily_metrics where code=%s order by trade_date desc limit 1", (CODE,))
    rr = cur.fetchone()
    if rr: P("- 최신 daily_metrics(거래일|rs20_pctl): " + " | ".join(str(x) for x in rr))
    cur.execute("select jsonb_array_length(summary_lines), updated_at::text, left(summary_text, 100) from stock_overview where code=%s", (CODE,))
    rr = cur.fetchone()
    P("- stock_overview: " + ("없음" if not rr else " | ".join(str(x) for x in rr)))
    if CODE == "498150":
        cur.execute("select trade_date::text from daily_price where code=%s order by trade_date limit 3", (CODE,))
        P("- 498150 첫 거래일 3개: " + ", ".join(x[0] for x in cur.fetchall()))

P("\n## 3) stock_overview 총 행수 / active STOCK 수")
cur.execute("select count(*) from stock_overview"); P("stock_overview=" + str(cur.fetchone()[0]))
cur.execute("select count(*) from stocks where security_type='STOCK' and is_active"); P("active STOCK=" + str(cur.fetchone()[0]))
cur.execute("select max(trade_date)::text from daily_price"); P("max(daily_price.trade_date)=" + str(cur.fetchone()[0]))

P("\n## 4) sector_daily 바이오 / 금융 최근 6거래일")
for sec in ("바이오", "금융"):
    cur.execute("select trade_date::text, stock_count from sector_daily where sector=%s order by trade_date desc limit 6", (sec,))
    P(f"- {sec}: " + " / ".join(f"{d} {n}" for d, n in cur.fetchall()))

P("\n## 5) 업종별 v_stock_sector(활성 STOCK) vs sector_daily 최신일 stock_count")
cur.execute("""select v.sector, count(*) from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and s.is_active group by 1 order by 2 desc""")
cnt = dict(cur.fetchall())
cur.execute("""select sector, stock_count, trade_date::text from sector_daily
where trade_date=(select max(trade_date) from sector_daily) order by stock_count desc""")
for sec, sc, d in cur.fetchall():
    flag = "" if cnt.get(sec) == sc else "  <-- 차이"
    P(f"- {sec}: v_stock_sector {cnt.get(sec)} vs sector_daily({d}) {sc}{flag}")

P("\n## 6) sector_daily 최신일 누락 종목 (활성 STOCK인데 daily_price 12-30 행 없음/close<=0)")
cur.execute("""select s.code, s.name, v.sector, s.market, s.security_type
from stocks s join v_stock_sector v on v.code=s.code
left join daily_price p on p.code=s.code and p.trade_date='2026-12-30'
where s.security_type='STOCK' and s.is_active and (p.code is null or p.close is null or p.close<=0)
order by v.sector, s.code""")
rows = cur.fetchall()
P("건수: " + str(len(rows)))
for r in rows: P("- " + " | ".join(str(x) for x in r))

P("\n## 7) 참고: 100790 관련 흔적 (etf_master/etf_daily)")
for tbl in ("etf_master", "etf_daily"):
    try:
        cur.execute(f"select count(*) from {tbl} where code='100790'")
        P(f"{tbl} 100790 행수: " + str(cur.fetchone()[0]))
    except Exception as e:
        P(f"{tbl} 조회 오류: " + repr(e))

P("\n## 8) 참고: 활성 stocks 중 security_type='ETF'인데 이름이 운용사/증권사 계열(미래에셋|한국투자 등)인 행")
cur.execute("""select code, name, market, sector_krx, is_active, first_seen from stocks
where security_type='ETF' and name ~ '(미래에셋|한국투자|삼성|KB|신한|NH|하나|메리츠)' order by name limit 30""")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

open("_probe_338220_verify.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
