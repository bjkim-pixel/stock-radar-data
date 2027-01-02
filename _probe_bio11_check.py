# -*- coding: utf-8 -*-
"""읽기 전용 점검(2027-01-02): 국내 바이오 11종목 등록 여부·업종·데이터 상태 확인."""
import os, psycopg2

CODES = ["468530", "494120", "445680", "475960", "340450",
         "394800", "476040", "458870", "376900", "388870", "382150"]
NAMES = ["프로티나", "큐리오시스", "큐리옥스바이오시스템즈", "토모큐브", "지씨지놈",
         "쓰리빌리언", "오가노이드사이언스", "씨어스테크놀로지", "로킷헬스케어",
         "파로스아이바이오", "온코크로스"]
FRAGS = ["프로티나", "큐리오", "큐리옥스", "토모큐브", "지씨지놈", "쓰리빌리언",
         "오가노이드", "씨어스", "로킷", "파로스", "온코크로스"]

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.set_session(readonly=True, autocommit=True)
cur = c.cursor()
out = []
def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))

P("# 바이오 11종목 사전 점검 (2027-01-02)")
P("대상 코드: " + ", ".join(CODES))
P("대상 이름: " + ", ".join(NAMES))

P("\n## 1) 코드 기준 stocks / 업종")
cur.execute("""select s.code, s.name, s.market, s.security_type, s.sector_krx, coalesce(so.sector_override,'-') ov,
       v.sector, s.listed_shares, s.is_active, s.first_seen, s.last_seen
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by s.code""", (CODES,))
P("code | name | market | security_type | sector_krx | override | 화면sector | listed_shares | active | first_seen | last_seen")
rows = cur.fetchall()
if not rows:
    P("(stocks에 해당 코드 없음)")
for r in rows:
    P(" | ".join(str(x) for x in r))
found_codes = {r[0] for r in rows}

P("\n## 2) 이름 부분일치로 stocks 전체 검색 (다른 코드/오분류/표기차이 확인)")
cur.execute("""select s.code, s.name, s.market, s.security_type, s.sector_krx, coalesce(so.sector_override,'-') ov,
       v.sector, s.is_active, s.first_seen
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.name ~ %s order by s.name""", ("|".join(FRAGS),))
rows = cur.fetchall()
P("건수: " + str(len(rows)))
for r in rows:
    tag = "  <== 대상코드" if r[0] in CODES else ""
    P("- " + " | ".join(str(x) for x in r) + tag)

P("\n## 3) etf_master 에 대상 코드가 있는지")
try:
    cur.execute("select code, name from etf_master where code = any(%s)", (CODES,))
    r = cur.fetchall()
    P("etf_master 건수: " + str(len(r)) + ("" if not r else " / " + str(r)))
except Exception as e:
    P("etf_master 조회 오류: " + repr(e))

P("\n## 4) 종목별 데이터 상태 (stocks에 있는 코드만)")
for CODE, NM in zip(CODES, NAMES):
    if CODE not in found_codes:
        P(f"\n### {CODE} {NM} — stocks 미등록")
        # 그래도 데이터가 남아 있는지 확인
        cur.execute("""select (select count(*) from daily_price where code=%s),
                              (select count(*) from daily_metrics where code=%s),
                              (select count(*) from stock_overview where code=%s)""", (CODE,)*3)
        r = cur.fetchone()
        P(f"- daily_price={r[0]} | daily_metrics={r[1]} | stock_overview={r[2]}")
        continue
    cur.execute("""
    select (select count(*) from daily_price where code=%s),
           (select min(trade_date)::text from daily_price where code=%s),
           (select max(trade_date)::text from daily_price where code=%s),
           (select count(*) from daily_flow where code=%s),
           (select count(*) from daily_program where code=%s),
           (select count(*) from daily_metrics where code=%s),
           (select count(*) from daily_metrics where code=%s and trade_date between '2026-01-01' and '2026-12-30'),
           (select count(*) from signals where code=%s)
    """, (CODE,)*8)
    r = cur.fetchone()
    P(f"\n### {CODE} {NM}")
    P(f"- daily_price={r[0]} ({r[1]}~{r[2]}) | daily_flow={r[3]} | daily_program={r[4]} | daily_metrics={r[5]} (2026년 {r[6]}) | signals={r[7]}")
    cur.execute("select trade_date::text, close, change_pct, trade_amount, market_cap from daily_price where code=%s order by trade_date desc limit 1", (CODE,))
    rr = cur.fetchone()
    if rr:
        P("- 최신 daily_price(거래일|종가|등락률|거래대금|시총): " + " | ".join(str(x) for x in rr))
    cur.execute("select trade_date::text, rs20_pctl from daily_metrics where code=%s order by trade_date desc limit 1", (CODE,))
    rr = cur.fetchone()
    if rr:
        P("- 최신 daily_metrics(거래일|rs20_pctl): " + " | ".join(str(x) for x in rr))
    cur.execute("select jsonb_array_length(summary_lines), updated_at::text, left(summary_text, 80) from stock_overview where code=%s", (CODE,))
    rr = cur.fetchone()
    P("- stock_overview: " + ("없음" if not rr else " | ".join(str(x) for x in rr)))

P("\n## 5) 전체 현황")
cur.execute("select count(*) from stocks where security_type='STOCK' and is_active"); P("active STOCK=" + str(cur.fetchone()[0]))
cur.execute("select count(*) from stock_overview"); P("stock_overview=" + str(cur.fetchone()[0]))
cur.execute("select max(trade_date)::text from daily_price"); P("max(daily_price.trade_date)=" + str(cur.fetchone()[0]))
cur.execute("select max(trade_date)::text from daily_metrics"); P("max(daily_metrics.trade_date)=" + str(cur.fetchone()[0]))
cur.execute("select max(trade_date)::text from sector_daily"); P("max(sector_daily.trade_date)=" + str(cur.fetchone()[0]))

P("\n## 6) 업종 목록 (활성 STOCK, v_stock_sector 기준)")
cur.execute("""select v.sector, count(*) from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and s.is_active group by 1 order by 2 desc""")
for sec, n in cur.fetchall():
    P(f"- {sec}: {n}")

P("\n## 7) sector_daily 최신일 업종별 종목수")
cur.execute("""select sector, stock_count, trade_date::text from sector_daily
where trade_date=(select max(trade_date) from sector_daily) order by stock_count desc""")
for sec, sc, d in cur.fetchall():
    P(f"- {sec}: {sc} ({d})")

P("\n## 8) 활성 STOCK인데 최신일(2026-12-30) daily_price 없는 종목")
cur.execute("""select s.code, s.name, v.sector, s.market
from stocks s join v_stock_sector v on v.code=s.code
left join daily_price p on p.code=s.code and p.trade_date='2026-12-30'
where s.security_type='STOCK' and s.is_active and (p.code is null or p.close is null or p.close<=0)
order by v.sector, s.code""")
rows = cur.fetchall()
P("건수: " + str(len(rows)))
for r in rows:
    P("- " + " | ".join(str(x) for x in r))

open("_probe_bio11_check.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
