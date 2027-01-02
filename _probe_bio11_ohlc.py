# -*- coding: utf-8 -*-
"""읽기 전용 진단(2027-01-02): 신규 8종목 최근 6거래일 OHLCV — 웹(WISEreport) 시세와 차이나는지 확인."""
import os, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
c.set_session(readonly=True, autocommit=True)
cur = c.cursor()
CODES = ["494120", "475960", "394800", "476040", "458870", "376900", "388870", "382150", "468530"]
out = ["# 신규 8종목 최근 6거래일 OHLCV (2027-01-02)", ""]
for cd in CODES:
    cur.execute("""select trade_date::text, open, high, low, close, change, change_pct, volume, trade_amount, is_partial, source
                   from daily_price where code=%s order by trade_date desc limit 6""", (cd,))
    out.append(f"## {cd}")
    out.append("date | open | high | low | close | change | pct | volume | amount(억) | partial | source")
    for r in cur.fetchall():
        out.append(" | ".join(str(x) for x in r[:9]) + f" | {r[9]} | {r[10]}")
    out.append("")

# 같은 날 기존 종목과 비교: 468530(프로티나) 12-30 종가 110400 은 웹과 일치.
# KIS 원천이 12-30에 다른 값을 준 것인지, 특정 종목만 그런지 보기 위해 12-30 등락률 분포와 함께 12-29 종가 확인
out.append("## 참고: 8종목 12-29/12-30 종가 비교")
for cd in CODES[:8]:
    cur.execute("""select trade_date::text, close from daily_price where code=%s and trade_date in ('2026-12-29','2026-12-30') order by trade_date""", (cd,))
    out.append(f"- {cd}: " + ", ".join(f"{d} {x}" for d, x in cur.fetchall()))

open("_probe_bio11_ohlc.md", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("\n".join(out))
