# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31): 용량 상위 표의 기간·행 수·크기 — 정리 옵션 산정용."""
import os, psycopg2
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
out = []
for t, dc in [("daily_metrics","trade_date"),("daily_price","trade_date"),("daily_flow","trade_date"),("daily_program","trade_date"),
              ("us_daily","trade_date"),("intraday_hourly","trade_date"),("gap_open","trade_date"),("etf_daily","trade_date"),
              ("sector_surge_daily","trade_date"),("stock_monthly","ym"),("etf_holdings_daily","d"),("f13_holding","period"),
              ("signals","trade_date"),("auto_diag","trade_date"),("global_series_daily","trade_date"),("flow_rank_daily","trade_date"),
              ("ovs_earnings","period"),("etf_investor_daily","d"),("sector_daily","trade_date")]:
    try:
        cur.execute(f"select count(*), min({dc})::text, max({dc})::text, pg_size_pretty(pg_total_relation_size('public.{t}')) from public.{t}")
        out.append(f"{t}: {cur.fetchone()}")
    except Exception as e:
        out.append(f"{t}: ERR {e}")
# daily_metrics 월별 행수(대략)
cur.execute("""select to_char(trade_date,'YYYY-MM') m, count(*), pg_size_pretty((pg_total_relation_size('public.daily_metrics')*count(*)/nullif((select count(*) from public.daily_metrics),0))::bigint) from public.daily_metrics group by 1 order by 1""")
out.append("\n## daily_metrics 월별 (행수·비례 크기 추정)")
for r in cur.fetchall(): out.append("- " + " | ".join(map(str, r)))
cur.execute("select pg_size_pretty(pg_relation_size('public.daily_metrics')), pg_size_pretty(pg_indexes_size('public.daily_metrics')), pg_size_pretty(pg_total_relation_size('public.daily_metrics'))")
out.append("daily_metrics table/index/total: " + str(cur.fetchone()))
cur.execute("select pg_size_pretty(pg_database_size(current_database()))")
out.append("DB: " + str(cur.fetchone()))
print("\n".join(out))
open("_probe_egress.md","w",encoding="utf-8").write("\n".join(out)+"\n")
