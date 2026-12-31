# -*- coding: utf-8 -*-
"""읽기 전용 시험(2026-12-31): px_cache 새 함수(fetch_rows 사용처, fetch_static)가 원래 조회와 같은 결과를 내는지 확인."""
import os, sys, time, tempfile, psycopg2
out = []
os.environ["PX_CACHE_DIR"] = tempfile.mkdtemp(prefix="pxct_")
import px_cache
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.set_session(readonly=True, autocommit=True); cur = c.cursor()

def norm(rows): return sorted(tuple((type(v).__name__, repr(v)) for v in r) for r in rows)

tests = [
  ("global_series_load", "select symbol, trade_date, close from global_series_daily where trade_date >= '2025-08-17' order by trade_date", (), "trade_date"),
  ("gl_etf_pack_px", "select code, trade_date, close from etf_daily where code = any(%s) and trade_date >= %s order by trade_date", (["426020","426030","283580","414780"], __import__("datetime").date(2025,9,1)), "trade_date"),
]
for key, sql, params, dc in tests:
    t0=time.time(); _, a = px_cache.fetch_rows(cur, key, sql, params, date_col=dc); t1=time.time()
    _, b = px_cache.fetch_rows(cur, key, sql, params, date_col=dc); t2=time.time()
    cur.execute(sql, params); p = cur.fetchall(); t3=time.time()
    out.append(f"{key}: rows={len(a)} first={t1-t0:.2f}s second(cache)={t2-t1:.2f}s plain={t3-t2:.2f}s same={norm(a)==norm(p) and norm(b)==norm(p)}")
for key, sql, params in [
  ("global_etf_holdings", "select etf_symbol, rank, stock_code, stock_name, weight, change_pct, exch from etf_holdings order by etf_symbol, rank", ()),
  ("sm_stocks", "select code, name, market from stocks", ()),
  ("sm_sector", "select code, sector from v_stock_sector", ()),
  ("lead_stocks", "select s.code, s.name, coalesce(o.sector_override, s.sector_krx) from stocks s left join sector_override o using(code) where s.security_type='STOCK'", ()),
  ("gl_etf_holdings_us", "select etf_symbol, stock_code, stock_name, weight, change_pct, exch from etf_holdings where etf_symbol like 'US:%%' order by etf_symbol, rank", ()),
]:
    t0=time.time(); _, a = px_cache.fetch_static(cur, key, sql, params); t1=time.time()
    _, b = px_cache.fetch_static(cur, key, sql, params); t2=time.time()
    cur.execute(sql, params); p = cur.fetchall(); t3=time.time()
    out.append(f"{key}: rows={len(a)} first={t1-t0:.2f}s second(cache)={t2-t1:.2f}s plain={t3-t2:.2f}s same={norm(a)==norm(p) and norm(b)==norm(p)}")
print("\n".join(out))
open("_probe_cache_test.md","w",encoding="utf-8").write("\n".join(out)+"\n")
