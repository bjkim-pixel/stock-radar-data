# -*- coding: utf-8 -*-
"""임시 점검: 일본 TSE 3종목(6762.T TDK / 9104.T 미쯔이O.S.K.상선 / 9107.T 카와사키 기선) 편입·수집 결과 검증 (검증 후 삭제)"""
import os, psycopg2
OUT = []
def log(s=""):
    print(s, flush=True); OUT.append(str(s))
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()

cur.execute("select code,excd,sym,rnk,name_ko,updated_at from us_top_asia where sym in ('6762','9104','9107') or code in ('6762.JP','9104.JP','9107.JP') order by rnk")
log("## us_top_asia 3종목:")
for r in cur.fetchall(): log("  " + str(r))
cur.execute("select count(*) from us_top_asia"); log("## us_top_asia total: " + str(cur.fetchone()))
cur.execute("select excd,count(*),min(rnk),max(rnk) from us_top_asia group by 1 order by 1"); log("## us_top_asia by excd: " + str(cur.fetchall()))
cur.execute("select code,excd,sym,rnk,name_ko from us_top_asia where excd='TSE' order by rnk desc limit 5"); log("## TSE rnk tail 5:")
for r in cur.fetchall(): log("  " + str(r))

cur.execute("""select code,kis_excd,kis_sym,name_en,name_ko,is_etf,ccy,sector,sector_std,last,base,h52p,l52p,per,pbr,eps,bps,mkt_cap,krw_rate,listed_shares,updated_at
  from us_master where code like '6762%' or code like '9104%' or code like '9107%' order by code""")
log("## us_master 6762/9104/9107*:")
for r in cur.fetchall(): log("  " + str(r))
cur.execute("select count(*) from us_master where code like '6762%' or code like '9104%' or code like '9107%'"); log("## us_master 3종목 count: " + str(cur.fetchone()))
cur.execute("select count(*) from us_master where kis_excd='TSE'"); log("## us_master TSE count: " + str(cur.fetchone()))

for c in ("6762.T", "9104.T", "9107.T"):
    cur.execute("select count(*),min(trade_date),max(trade_date) from us_daily where code=%s", (c,)); log(f"## us_daily {c}: " + str(cur.fetchone()))
    cur.execute("select trade_date,open,high,low,close,volume,amount,change_pct,listed_shares,collected_at from us_daily where code=%s order by trade_date desc limit 3", (c,))
    for r in cur.fetchall(): log(f"  {c} daily: " + str(r))
    cur.execute("select trade_date,open,high,low,close,volume,amount,change_pct from us_daily where code=%s order by trade_date asc limit 2", (c,))
    for r in cur.fetchall(): log(f"  {c} daily first: " + str(r))
    cur.execute("select count(*) from us_daily where code=%s and trade_date='2026-12-30' and volume>0", (c,)); log(f"## {c} 2026-12-30 row ok: " + str(cur.fetchone()))
    cur.execute("select base_date,rght_type,cash_per_share,ccy from us_rights where code=%s order by base_date desc limit 5", (c,)); log(f"## us_rights {c}: " + str(cur.fetchall()))
    cur.execute("select count(*) from us_daily where code=%s", (c.replace(".T", ".JP"),)); log(f"## us_daily {c.replace('.T','.JP')} rows (duplicate check): " + str(cur.fetchone()))

cur.execute("select max(trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE'"); mx = cur.fetchone()[0]; log("## TSE max trade_date: " + str(mx))
cur.execute("select count(*) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE' and d.trade_date=%s", (mx,)); log("## TSE rows on latest date: " + str(cur.fetchone()))
cur.execute("select m.code,m.name_ko,max(d.trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE' group by 1,2 having max(d.trade_date) < %s order by 3,1", (mx,)); log("## TSE stale (<max): " + str(cur.fetchall()))
cur.execute("select code,kis_sym,name_ko from us_master where kis_excd='TSE' and coalesce(trim(name_ko),'')=''"); log("## us_master TSE name_ko empty: " + str(cur.fetchall()))
cur.execute("select code from us_master where kis_excd='TSE' and code not in (select code from us_top_asia)"); log("## us_master TSE not in us_top_asia: " + str(cur.fetchall()))
cur.execute("select pg_size_pretty(pg_database_size(current_database()))"); log("## DB size: " + str(cur.fetchone()))
open("jp3_verify.md", "w", encoding="utf-8").write("\n".join(OUT))
