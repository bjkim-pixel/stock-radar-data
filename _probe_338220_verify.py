# -*- coding: utf-8 -*-
"""읽기 전용 검증(2027-01-01): 뷰노(338220)·소마젠(950200) 등록·업종·백필·기업개요 확인."""
import os, psycopg2
CODES = ["338220", "950200"]
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
def P(*a): out.append(" ".join("" if x is None else str(x) for x in a))

P("# 뷰노(338220)·소마젠(950200) 상태 점검")
for CODE in CODES:
    P(f"\n## {CODE} stocks / 업종")
    cur.execute("""
    select s.code, s.name, s.market, s.security_type, s.sector_krx, coalesce(so.sector_override,'-') ov, v.sector,
           s.listed_shares, s.is_active, s.first_seen, s.last_seen
    from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
    where s.code=%s
    """, (CODE,))
    rows = cur.fetchall()
    P("code | name | market | security_type | sector_krx | override | 화면sector | listed_shares | active | first_seen | last_seen")
    if not rows: P("(stocks에 없음)")
    for r in rows: P(" | ".join(str(x) for x in r))

    cur.execute("select count(*) from sector_override where code=%s", (CODE,))
    P("sector_override 행수: " + str(cur.fetchone()[0]))

    P(f"\n## {CODE} 행수")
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
    P(f"daily_price={r[0]} ({r[1]}~{r[2]}) | daily_flow={r[3]} ({r[4]}~{r[5]}) | daily_program={r[6]} ({r[7]}~{r[8]})")

    cur.execute("""
    select (select count(*) from daily_metrics where code=%s),
           (select count(*) from daily_metrics where code=%s and trade_date between '2026-01-01' and '2026-12-30'),
           (select min(trade_date)::text from daily_metrics where code=%s),
           (select max(trade_date)::text from daily_metrics where code=%s),
           (select count(*) from signals where code=%s)
    """, (CODE,)*5)
    r = cur.fetchone()
    P(f"daily_metrics(전체)={r[0]} | daily_metrics(2026-01-01~12-30)={r[1]} | ({r[2]}~{r[3]}) | signals={r[4]}")

    P(f"\n## {CODE} 최신일 행")
    cur.execute("select trade_date::text, close, change_pct, trade_amount, market_cap from daily_price where code=%s order by trade_date desc limit 2", (CODE,))
    for r in cur.fetchall(): P("daily_price " + " | ".join(str(x) for x in r))
    cur.execute("select trade_date::text, rs20_pctl from daily_metrics where code=%s order by trade_date desc limit 2", (CODE,))
    for r in cur.fetchall(): P("daily_metrics " + " | ".join(str(x) for x in r))

    P(f"\n## {CODE} stock_overview")
    try:
        cur.execute("select code, jsonb_array_length(summary_lines), updated_at::text, left(summary_text, 120) from stock_overview where code=%s", (CODE,))
        rows = cur.fetchall()
        if not rows: P("(stock_overview에 없음)")
        for r in rows: P(" | ".join(str(x) for x in r))
    except Exception as e:
        P("오류: " + repr(e))

P("\n## stock_overview 총 행수")
cur.execute("select count(*) from stock_overview")
P(str(cur.fetchone()[0]))

P("\n## sector_daily 바이오 최근 8거래일")
cur.execute("select trade_date::text, sector, stock_count from sector_daily where sector='바이오' order by trade_date desc limit 8")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 업종별 v_stock_sector 종목수 vs sector_daily 최신일 stock_count (STOCK 전체)")
cur.execute("""select v.sector, count(*) from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and s.is_active group by 1 order by 2 desc""")
cnt = dict(cur.fetchall())
cur.execute("""select sector, stock_count, trade_date::text from sector_daily
where trade_date=(select max(trade_date) from sector_daily) order by stock_count desc""")
for sec, sc, d in cur.fetchall():
    P(f"- {sec}: v_stock_sector {cnt.get(sec)} vs sector_daily({d}) stock_count {sc}")

P("\n## 바이오 업종 종목 목록 중 338220·950200 포함 여부")
cur.execute("""select s.code, s.name, s.market, v.sector from stocks s join v_stock_sector v on v.code=s.code
where v.sector='바이오' and s.code in ('338220','950200') order by s.code""")
for r in cur.fetchall(): P("- " + " | ".join(str(x) for x in r))

P("\n## 전체 바이오 종목 수 (stocks STOCK active, v_stock_sector)")
cur.execute("""select count(*) from stocks s join v_stock_sector v on v.code=s.code where s.security_type='STOCK' and s.is_active and v.sector='바이오'""")
P(str(cur.fetchone()[0]))

P("\n## daily_price 최신일 / 전체 종목수")
cur.execute("select max(trade_date)::text from daily_price")
P("max(daily_price.trade_date)=" + str(cur.fetchone()[0]))
cur.execute("select count(*) from stocks where security_type='STOCK' and is_active")
P("active STOCK 종목수=" + str(cur.fetchone()[0]))

open("_probe_338220_verify.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
