# -*- coding: utf-8 -*-
"""임시 점검: 일본 TSE 3종목(6762 TDK / 9104 미쓰이OSK / 9107 카와사키기선) 편입 전 중복·형식 확인 (검증 후 삭제)"""
import os, psycopg2
OUT = []
def log(s=""):
    print(s, flush=True); OUT.append(str(s))

conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()

cur.execute("select column_name, data_type from information_schema.columns where table_schema='public' and table_name='us_top_asia' order by ordinal_position")
log("## us_top_asia columns: " + ", ".join(f"{a}:{b}" for a, b in cur.fetchall()))

cur.execute("select excd, count(*), min(rnk), max(rnk) from us_top_asia group by 1 order by 1")
log("## us_top_asia by excd: " + str(cur.fetchall()))

cur.execute("select count(*) from us_master where kis_excd='TSE'"); log("## us_master TSE count: " + str(cur.fetchone()))
cur.execute("select count(*) from us_top_asia where excd='TSE'"); log("## us_top_asia TSE count: " + str(cur.fetchone()))

for sym in ("6762", "9104", "9107"):
    cur.execute("select code,kis_excd,kis_sym,rnk,name_ko,updated_at from us_top_asia where code ilike %s or kis_sym=%s or code ilike %s",
                (f"%{sym}%", sym, f"{sym}.%"))
    log(f"## us_top_asia match {sym}: " + str(cur.fetchall()))
    cur.execute("""select code,kis_excd,kis_sym,name_en,name_ko,is_etf,ccy,sector,last,base,h52p,l52p,per,pbr,eps,bps,mkt_cap,krw_rate,listed_shares,updated_at
      from us_master where code ilike %s or kis_sym=%s or code ilike %s order by code""", (f"%{sym}%", sym, f"{sym}.%"))
    rows = cur.fetchall()
    log(f"## us_master match {sym} ({len(rows)}):")
    for r in rows: log("  " + str(r))
    cur.execute("select code, count(*), min(trade_date), max(trade_date) from us_daily where code ilike %s or code ilike %s group by 1 order by 1", (f"{sym}.%", f"%{sym}%"))
    log(f"## us_daily {sym}*: " + str(cur.fetchall()))
    cur.execute("select code, count(*) from us_rights where code ilike %s or code ilike %s group by 1 order by 1", (f"{sym}.%", f"%{sym}%"))
    log(f"## us_rights {sym}*: " + str(cur.fetchall()))

# 이름 기반 검색
cur.execute("""select code,kis_excd,kis_sym,name_en,name_ko,sector,last,mkt_cap from us_master
  where name_ko ilike any(array['%TDK%','%티디케이%','%OSK%','%오에스케이%','%미쓰이%','%미쯔이%','%商船%','%카와사키기선%','%가와사키기선%','%카와사키기선%','%Kawasaki Kisen%','%K LINE%','%K-Line%'])
     or name_en ilike any(array['%TDK%','%OSK%','%Mitsui O.S.K%','%Kawasaki Kisen%','%K LINE%'])
  order by kis_excd, code""")
log("## us_master name search (TDK/OSK/미쓰이/카와사키기선):")
for r in cur.fetchall(): log("  " + str(r))

# us_master TSE 중 us_top_asia 누락 목록
cur.execute("select code,kis_sym,rnk,name_ko from us_top_asia where excd='TSE'")
top = {r[0]: (r[2], r[3]) for r in cur.fetchall()}
cur.execute("select code,kis_sym,name_en,name_ko,last,mkt_cap,is_etf from us_master where kis_excd='TSE' order by code")
mst = cur.fetchall()
not_in_top = [r for r in mst if r[0] not in top]
log(f"## us_master TSE ({len(mst)}) not in us_top_asia ({len(not_in_top)}):")
for r in not_in_top: log("  " + str(r))
log("## us_top_asia TSE not in us_master: " + str([c for c in top if c not in {r[0] for r in mst}]))
log("## us_top_asia TSE name_ko null/empty: " + str([c for c in top if not (top[c][1] or '').strip()]))
log("## us_master TSE name_ko null/empty: " + str([r[0] for r in mst if not (r[3] or '').strip()]))

# jp.txt 등록 현황
p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "asia_lists", "jp.txt")
lines = []
for ln in open(p, encoding="utf-8"):
    ln = ln.strip()
    if not ln or ln.startswith("#"): continue
    parts = ln.split(None, 1); lines.append((parts[0], parts[1] if len(parts) > 1 else parts[0]))
log(f"## jp.txt lines {len(lines)} · last 3: " + str(lines[-3:]))
log("## jp.txt has 6762/9104/9107: " + str([x for x in lines if x[0] in ("6762","9104","9107")]))
log("## jp.txt dup codes: " + str([s for s in set(x[0] for x in lines) if sum(1 for y in lines if y[0]==s) > 1]))

# TSE 최신 거래일/행수
cur.execute("select max(trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE'"); log("## TSE max trade_date: " + str(cur.fetchone()))
cur.execute("select count(*) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE' and d.trade_date=(select max(trade_date) from us_daily d2 join us_master m2 on m2.code=d2.code where m2.kis_excd='TSE')")
log("## TSE rows on latest date: " + str(cur.fetchone()))
cur.execute("select pg_size_pretty(pg_database_size(current_database()))"); log("## DB size: " + str(cur.fetchone()))
open("jp3_dup.md", "w", encoding="utf-8").write("\n".join(OUT))
