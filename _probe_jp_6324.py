# -*- coding: utf-8 -*-
"""임시 점검: 일본주식(하모닉드라이브 6324) 등록 전 중복·형식 확인 (검증 후 삭제)"""
import os, psycopg2
OUT = []
def log(s=""):
    print(s, flush=True); OUT.append(str(s))

conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()

cur.execute("select column_name, data_type from information_schema.columns where table_schema='public' and table_name='us_top_asia' order by ordinal_position")
log("## us_top_asia columns: " + ", ".join(f"{a}:{b}" for a, b in cur.fetchall()))

cur.execute("select excd, count(*), min(rnk), max(rnk) from us_top_asia group by 1 order by 1")
log("## us_top_asia by excd: " + str(cur.fetchall()))

cur.execute("select code,kis_excd,kis_sym,rnk,name_ko from us_top_asia where excd='TSE' order by rnk limit 12")
log("## TSE sample (first 12):")
for r in cur.fetchall(): log("  " + str(r))

cur.execute("select code,kis_excd,kis_sym,rnk,name_ko,updated_at from us_top_asia where code ilike %s or kis_sym=%s or name_ko ilike %s", ("%6324%", "6324", "%하모닉%"))
log("## us_top_asia match 6324/하모닉: " + str(cur.fetchall()))

cur.execute("select code,kis_excd,kis_sym,name_en,name_ko,is_etf,ccy,last,mkt_cap from us_master where code ilike %s or kis_sym=%s or name_ko ilike %s or name_en ilike %s", ("%6324%", "6324", "%하모닉%", "%harmonic%"))
log("## us_master match 6324/하모닉/harmonic: " + str(cur.fetchall()))

cur.execute("select count(*), min(trade_date), max(trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE'")
log("## TSE us_daily total/min/max: " + str(cur.fetchone()))
cur.execute("select m.code, m.kis_sym, m.name_ko, count(*), min(d.trade_date), max(d.trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE' group by 1,2,3 order by 6 desc, 1 limit 15")
log("## TSE us_daily by code (top latest 15):")
for r in cur.fetchall(): log("  " + str(r))
cur.execute("select max(trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE'")
mx = cur.fetchone()[0]; log("## TSE max trade_date: " + str(mx))
cur.execute("select m.code,m.kis_sym,m.name_ko,max(d.trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE' group by 1,2,3 having max(d.trade_date) < %s order by 4", (mx,))
log("## TSE stale (<max): " + str(cur.fetchall()))

# jp.txt 등록 현황
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "asia_lists", "jp.txt")
lines = []
for ln in open(p, encoding="utf-8"):
    ln = ln.strip()
    if not ln or ln.startswith("#"): continue
    parts = ln.split(None, 1); lines.append((parts[0], parts[1] if len(parts) > 1 else parts[0]))
cur.execute("select code, sym, name_ko from us_top_asia where excd='TSE'"); top = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
cur.execute("select code,kis_sym,name_ko from us_master where kis_excd='TSE'"); mst = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
miss_top = [(s, n) for s, n in lines if f"{s}.T" not in top]
miss_mst = [(s, n) for s, n in lines if f"{s}.T" not in mst]
log(f"## jp.txt lines {len(lines)} · us_top_asia TSE {len(top)} · us_master TSE {len(mst)}")
log(f"## jp.txt not in us_top_asia ({len(miss_top)}): " + str(miss_top))
log(f"## jp.txt not in us_master ({len(miss_mst)}): " + str(miss_mst))
log("## us_top_asia TSE not in us_master: " + str([c for c in top if c not in mst]))
log("## us_master TSE not in us_top_asia: " + str([c for c in mst if c not in top]))
log("## us_top_asia TSE name_ko null/empty: " + str([c for c in top if not (top[c][1] or '').strip()]))
log("## us_master TSE name_ko null/empty: " + str([c for c in mst if not (mst[c][1] or '').strip()]))

cur.execute("select count(*) from us_daily where code=%s", ("6324.T",)); log("## us_daily 6324.T rows: " + str(cur.fetchone()))
cur.execute("select count(*) from us_rights where code=%s", ("6324.T",)); log("## us_rights 6324.T rows: " + str(cur.fetchone()))
cur.execute("select pg_size_pretty(pg_database_size(current_database()))"); log("## DB size: " + str(cur.fetchone()))
open("jp_probe.md", "w", encoding="utf-8").write("\n".join(OUT))
