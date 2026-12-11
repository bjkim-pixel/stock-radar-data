# -*- coding: utf-8 -*-
# 2026-11-28(토) 휴장일에 수동 실행으로 잘못 들어간 행 정리
import os, psycopg2
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c = conn.cursor()
D, P = "2026-11-28", "2026-11-27"; O = ["# 휴장일 정리 결과\n"]
for t in ["ai_brief","ai_brief_perf","daily_metrics","daily_price","daily_program","ingest_log","market_daily","market_regime","record_wt","sector_daily","signals","smart_money_signal"]:
    c.execute(f'delete from public."{t}" where trade_date=%s', (D,)); O.append(f"- {t}: {c.rowcount}행 삭제")
# global_series_daily: 직전 거래일과 종가가 같은 행만 삭제(주말에도 움직이는 자산은 보존)
c.execute("""delete from global_series_daily g where trade_date=%s and exists (
  select 1 from global_series_daily p where p.symbol=g.symbol and p.trade_date=(select max(trade_date) from global_series_daily x where x.symbol=g.symbol and x.trade_date<%s) and p.close=g.close)""", (D, D))
O.append(f"- global_series_daily(전일과 동일 종가): {c.rowcount}행 삭제")
c.execute("select count(*) from global_series_daily where trade_date=%s", (D,)); O.append(f"  · 남은 11-28 행(실제 변동): {c.fetchone()[0]}")
for t, col in [("smart_money_state","as_of"),("flow_cap_ratio","as_of")]:
    c.execute(f'select ctid from public."{t}" where "{col}"=%s', (D,)); rows = c.fetchall(); ok = dl = 0
    for (cid,) in rows:
        c.execute("savepoint s")
        try:
            c.execute(f'update public."{t}" set "{col}"=%s where ctid=%s', (P, cid)); ok += 1
        except psycopg2.errors.UniqueViolation:
            c.execute("rollback to savepoint s"); c.execute(f'delete from public."{t}" where ctid=%s', (cid,)); dl += 1
    O.append(f"- {t}.{col}: {ok}행 {P}로 되돌림, {dl}행 삭제")
for t, col in [("smart_money_state","sell_sig_date"),("positions","peak_date"),("daily_metrics","high_period_date")]:
    c.execute(f'update public."{t}" set "{col}"=%s where "{col}"=%s', (P, D)); O.append(f"- {t}.{col}: {c.rowcount}행 되돌림")
conn.commit()
open("holiday_cleanup.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
