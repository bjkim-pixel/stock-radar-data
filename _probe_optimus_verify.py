# -*- coding: utf-8 -*-
"""임시 점검: 테슬라 옵티머스 밸류체인 9종목(ADI + 중국 A주 8) 등록·백필 결과 검증 (검증 후 삭제)"""
import os, psycopg2
OUT = []
def log(s=""):
    print(s, flush=True); OUT.append(str(s))
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()

TGT = [("NAS", "ADI"), ("SHS", "688017"), ("SZS", "002050"), ("SHS", "603728"), ("SHS", "603667"),
       ("SHS", "600699"), ("SHS", "601689"), ("SZS", "003021"), ("SHS", "603662")]

log("## us_top_asia by excd: " + str((cur.execute("select excd, count(*), min(rnk), max(rnk) from us_top_asia group by 1 order by 1") or cur.fetchall())))
cur.execute("select count(*) from us_top_asia"); log("## us_top_asia total: " + str(cur.fetchone()))

log("\n=== us_top_asia 9종목 ===")
for e, sym in TGT:
    cur.execute("select code, excd, sym, rnk, name_ko, updated_at from us_top_asia where excd=%s and sym=%s", (e, sym))
    rows = cur.fetchall(); log(f"  {e} {sym}: ({len(rows)}) " + str(rows))

log("\n=== us_master 9종목 (kis_excd,kis_sym 기준 행수) ===")
for e, sym in TGT:
    cur.execute("""select code, kis_excd, kis_sym, name_en, name_ko, is_etf, ccy, sector, sector_std, last, base, h52p, l52p, per, pbr, eps, bps,
                   mkt_cap, krw_rate, listed_shares, updated_at from us_master where kis_excd=%s and kis_sym=%s order by code""", (e, sym))
    rows = cur.fetchall(); log(f"  {e} {sym}: ({len(rows)})")
    for r in rows:
        log("    " + str(r))
    # 코드 변형 중복 점검
    cur.execute("select code, kis_excd from us_master where code like %s or code like %s", (sym + ".%", sym + "%"))
    vs = cur.fetchall(); log(f"    variants(code {sym}%): " + str(vs))

log("\n=== us_daily 9종목 ===")
for e, sym in TGT:
    cur.execute("select code from us_top_asia where excd=%s and sym=%s", (e, sym)); c = cur.fetchone()[0]
    cur.execute("select count(*), min(trade_date), max(trade_date), count(*) filter (where trade_date >= '2026-01-01') from us_daily where code=%s", (c,))
    log(f"  {c}: count/min/max/2026+ = " + str(cur.fetchone()))
    cur.execute("select trade_date, open, high, low, close, volume, amount, change_pct, listed_shares from us_daily where code=%s order by trade_date desc limit 2", (c,))
    for r in cur.fetchall(): log("     " + str(r))
    cur.execute("select count(*) from us_daily where code=%s and volume>0 and trade_date >= '2026-12-01'", (c,))
    log("     dec2026 active rows: " + str(cur.fetchone()))

log("\n=== 기타 ===")
cur.execute("select code, kis_excd, kis_sym, name_en, name_ko from us_master where kis_excd in ('SHS','SZS') and code not in (select code from us_top_asia) order by kis_excd, code")
log("## us_master SHS/SZS not in us_top_asia: " + str(cur.fetchall()))
cur.execute("select code, name_ko from us_top_asia where excd in ('SHS','SZS','NAS') and coalesce(trim(name_ko),'')=''")
log("## us_top_asia empty name_ko (SHS/SZS/NAS): " + str(cur.fetchall()))
cur.execute("select code, name_ko from us_master where kis_excd in ('SHS','SZS') and coalesce(trim(name_ko),'')=''")
log("## us_master SHS/SZS empty name_ko: " + str(cur.fetchall()))
cur.execute("select max(trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd in ('SHS','SZS')")
mx = cur.fetchone()[0]; log("## SHS/SZS max trade_date: " + str(mx))
cur.execute("select m.code, m.name_ko, max(d.trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd in ('SHS','SZS') group by 1,2 having max(d.trade_date) < %s order by 3,1", (mx,))
log("## SHS/SZS stale (<max): " + str(cur.fetchall()))
cur.execute("select m.code, m.name_ko, max(d.trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='NAS' and m.code in ('ADI') group by 1,2")
log("## NAS ADI max date: " + str(cur.fetchall()))
cur.execute("select count(*) from us_rights where code in (select code from us_top_asia where excd in ('SHS','SZS') )")
log("## us_rights SHS/SZS total rows: " + str(cur.fetchone()))
cur.execute("select code, count(*) from us_rights where code in (select code from us_top_asia where excd in ('SHS','SZS')) group by 1 order by 1")
log("## us_rights SHS/SZS by code: " + str(cur.fetchall()))
cur.execute("select pg_size_pretty(pg_database_size(current_database()))"); log("## DB size: " + str(cur.fetchone()))
open("optimus_verify.md", "w", encoding="utf-8").write("\n".join(OUT))
