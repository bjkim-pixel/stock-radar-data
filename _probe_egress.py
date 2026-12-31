# -*- coding: utf-8 -*-
"""읽기 전용 점검(2026-12-31): pg_stat_statements 핵심 SQL 호출/행 수와 pg_cron 예약."""
import os, psycopg2
out = []
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()
S = "extensions.pg_stat_statements"
pats = [
  ("portfolio_old", "s.security_type = $1 and p.close > $2%"),
  ("portfolio_old_upper", "%s.security_type = $1 AND p.close > $2%"),
  ("global_series_load", "%from global_series_daily where trade_date >= $1%"),
  ("regime_px", "%from daily_price p join stocks s on s.code = p.code where s.security_type = $1 and s.market in%"),
  ("sm_load", "%select p.code, p.trade_date, p.open, p.close, p.high, p.low, p.volume, p.trade_amount, p.market_cap, coalesce(f.foreign_net%"),
  ("etf_pack", "%from etf_daily where code = any(ARRAY%"),
  ("stocks_name", "SELECT code, name FROM stocks"),
  ("sector", "select code, sector from v_stock_sector"),
  ("stocks_all", "select code, name, market from stocks"),
]
for name, pat in pats:
    cur.execute(f"select sum(calls), sum(rows) from {S} where dbid=(select oid from pg_database where datname=current_database()) and query like %s", (pat,))
    out.append(f"{name}: {cur.fetchone()}")
cur.execute("""select jobid, jobname, schedule, active, left(command,90) from cron.job order by jobid""")
out.append("\n## cron.job")
for r in cur.fetchall(): out.append("- " + " | ".join(map(str, r)))
cur.execute("""select jobid, status, start_time, left(return_message,60) from cron.job_run_details order by start_time desc limit 15""")
out.append("\n## 최근 cron 실행 15")
for r in cur.fetchall(): out.append("- " + " | ".join(map(str, r)))
open("_probe_egress.md","w",encoding="utf-8").write("\n".join(out)+"\n")
print("\n".join(out))
