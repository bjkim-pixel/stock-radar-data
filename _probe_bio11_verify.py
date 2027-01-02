# -*- coding: utf-8 -*-
"""읽기 전용 최종 검증(2027-01-02): 바이오 11종목 등록·업종·백필·메트릭·기업개요 확인."""
import os, psycopg2

CODES = ["468530", "494120", "445680", "475960", "340450",
         "394800", "476040", "458870", "376900", "388870", "382150"]
NAMES = ["프로티나", "큐리오시스", "큐리옥스바이오시스템즈", "토모큐브", "지씨지놈",
         "쓰리빌리언", "오가노이드사이언스", "씨어스", "로킷헬스케어", "파로스아이바이오", "온코크로스"]
STATUS = {"468530": "기존", "445680": "기존", "340450": "기존(12-31 등록)",
          "494120": "신규", "475960": "신규", "394800": "신규", "476040": "신규",
          "458870": "신규", "376900": "신규", "388870": "신규", "382150": "신규"}

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.set_session(readonly=True, autocommit=True)
cur = c.cursor()
out = []
def P(*a):
    out.append(" ".join("" if x is None else str(x) for x in a))

P("# 바이오 11종목 최종 검증 (2027-01-02)")
P("대상: " + ", ".join(f"{n}({c})" for c, n in zip(CODES, NAMES)))

P("\n## 1) stocks / 업종 / 상태")
cur.execute("""select s.code, s.name, s.market, s.security_type, s.is_active, s.sector_krx,
       coalesce(so.sector_override,'-') ov, v.sector, s.listed_shares, s.first_seen, s.last_seen
from stocks s left join sector_override so on so.code=s.code left join v_stock_sector v on v.code=s.code
where s.code = any(%s) order by s.code""", (CODES,))
rows = {r[0]: r for r in cur.fetchall()}
P("code | name | market | security_type | active | sector_krx | override | 화면sector | listed_shares | first_seen | last_seen")
for cd in CODES:
    r = rows.get(cd)
    P((" | ".join(str(x) for x in r)) if r else f"{cd} | (stocks 없음)")

P("\n## 2) 종목별 데이터 (행수·최신 거래일·종가·rs20·기업개요)")
P("code | name | 상태 | daily_price | 범위 | daily_flow | daily_program | daily_metrics | 최신 거래일 | 종가 | 등락률% | 거래대금(억) | 시총(억) | rs20_pctl | 기업개요(줄·갱신) | signals")
for cd, nm in zip(CODES, NAMES):
    cur.execute("""select count(*), min(trade_date)::text, max(trade_date)::text from daily_price where code=%s""", (cd,))
    dp = cur.fetchone()
    cur.execute("select count(*) from daily_flow where code=%s", (cd,)); df = cur.fetchone()[0]
    cur.execute("select count(*) from daily_program where code=%s", (cd,)); dpg = cur.fetchone()[0]
    cur.execute("select count(*) from daily_metrics where code=%s", (cd,)); dm = cur.fetchone()[0]
    cur.execute("select count(*) from signals where code=%s", (cd,)); sg = cur.fetchone()[0]
    cur.execute("select trade_date::text, close, change_pct, trade_amount, market_cap from daily_price where code=%s order by trade_date desc limit 1", (cd,))
    lp = cur.fetchone()
    cur.execute("select rs20_pctl from daily_metrics where code=%s order by trade_date desc limit 1", (cd,))
    rs = cur.fetchone()
    cur.execute("select jsonb_array_length(summary_lines), updated_at::text from stock_overview where code=%s", (cd,))
    ov = cur.fetchone()
    P(" | ".join([
        cd, nm, STATUS[cd],
        str(dp[0]), f"{dp[1]}~{dp[2]}", str(df), str(dpg), str(dm),
        (lp[0] if lp else "-"), (str(lp[1]) if lp else "-"), (f"{lp[2]:.2f}" if lp and lp[2] is not None else "-"),
        (f"{lp[3]/1e8:.1f}" if lp and lp[3] else "-"), (f"{lp[4]/1e8:.1f}" if lp and lp[4] else "-"),
        (f"{rs[0]:.2f}" if rs and rs[0] is not None else "-"),
        (f"{ov[0]}줄 · {ov[1][:16]}" if ov else "없음"), str(sg),
    ]))

P("\n## 3) 전체 현황")
cur.execute("select count(*) from stocks where security_type='STOCK' and is_active"); P("active STOCK=" + str(cur.fetchone()[0]))
cur.execute("select count(*) from stock_overview"); P("stock_overview=" + str(cur.fetchone()[0]))
cur.execute("select max(trade_date)::text from daily_price"); P("max(daily_price.trade_date)=" + str(cur.fetchone()[0]))
cur.execute("select max(trade_date)::text from daily_metrics"); P("max(daily_metrics.trade_date)=" + str(cur.fetchone()[0]))
cur.execute("select max(trade_date)::text from sector_daily"); P("max(sector_daily.trade_date)=" + str(cur.fetchone()[0]))
cur.execute("select count(*) from daily_metrics where trade_date='2026-12-30'"); P("daily_metrics(2026-12-30)=" + str(cur.fetchone()[0]))

P("\n## 4) sector_daily '바이오' 최근 6거래일")
cur.execute("select trade_date::text, stock_count from sector_daily where sector='바이오' order by trade_date desc limit 6")
P(" / ".join(f"{d} {n}" for d, n in cur.fetchall()))

P("\n## 5) 업종별 v_stock_sector(활성 STOCK) vs sector_daily 최신일")
cur.execute("""select v.sector, count(*) from stocks s join v_stock_sector v on v.code=s.code
where s.security_type='STOCK' and s.is_active group by 1 order by 2 desc""")
cnt = dict(cur.fetchall())
cur.execute("""select sector, stock_count from sector_daily where trade_date=(select max(trade_date) from sector_daily) order by stock_count desc""")
for sec, sc in cur.fetchall():
    flag = "" if cnt.get(sec) == sc else "  <-- 차이"
    P(f"- {sec}: v_stock_sector {cnt.get(sec)} vs sector_daily {sc}{flag}")

P("\n## 6) 활성 STOCK인데 2026-12-30 daily_price 없는 종목")
cur.execute("""select s.code, s.name, v.sector, s.market from stocks s join v_stock_sector v on v.code=s.code
left join daily_price p on p.code=s.code and p.trade_date='2026-12-30'
where s.security_type='STOCK' and s.is_active and (p.code is null or p.close is null or p.close<=0)
order by v.sector, s.code""")
rr = cur.fetchall()
P("건수: " + str(len(rr)))
for x in rr: P("- " + " | ".join(str(y) for y in x))

P("\n## 7) 2026-12-30 바이오 업종 상승률 상위 15 (신규 포함 확인용)")
cur.execute("""select p.code, s.name, p.change_pct, p.trade_amount, p.market_cap, m.rs20_pctl
from daily_price p join stocks s on s.code=p.code join v_stock_sector v on v.code=p.code
left join daily_metrics m on m.code=p.code and m.trade_date=p.trade_date
where v.sector='바이오' and p.trade_date='2026-12-30' and p.close>0
order by p.change_pct desc nulls last limit 15""")
for x in cur.fetchall():
    P("- " + " | ".join(str(y) for y in x))

P("\n## 8) 신규 8종목 날짜 범위 첫 3일 (상장일 확인용)")
for cd in ["494120", "475960", "394800", "476040", "458870", "376900", "388870", "382150"]:
    cur.execute("select trade_date::text from daily_price where code=%s order by trade_date limit 3", (cd,))
    P(f"- {cd}: " + ", ".join(x[0] for x in cur.fetchall()))

open("_probe_bio11_verify.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
