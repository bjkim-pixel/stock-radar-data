# -*- coding: utf-8 -*-
"""임시 점검 3: 하모닉드라이브(6324.JP) 등록·수집 결과 검증 (검증 후 삭제)"""
import os, json, psycopg2
OUT = []
def log(s=""):
    print(s, flush=True); OUT.append(str(s))
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()

cur.execute("select code,excd,sym,rnk,name_ko,updated_at from us_top_asia where code in ('6324.JP','4519.JP') or sym='6324'")
log("## us_top_asia 6324/4519: " + str(cur.fetchall()))
cur.execute("select count(*) from us_top_asia"); log("## us_top_asia total: " + str(cur.fetchone()))
cur.execute("select excd,count(*),max(rnk) from us_top_asia group by 1 order by 1"); log("## us_top_asia by excd: " + str(cur.fetchall()))
cur.execute("select code,excd,sym,rnk,name_ko from us_top_asia where excd='TSE' order by rnk desc limit 3"); log("## TSE top rnk tail: " + str(cur.fetchall()))

cur.execute("""select code,kis_excd,kis_sym,name_en,name_ko,is_etf,ccy,sector,last,base,h52p,l52p,per,pbr,eps,bps,mkt_cap,krw_rate,listed_shares,updated_at
  from us_master where code like '6324%'""")
for r in cur.fetchall(): log("## us_master 6324*: " + str(r))
cur.execute("select count(*) from us_master where code like '6324%'"); log("## us_master 6324* count: " + str(cur.fetchone()))
cur.execute("select count(*) from us_master where kis_excd='TSE'"); log("## us_master TSE count: " + str(cur.fetchone()))

cur.execute("select count(*),min(trade_date),max(trade_date) from us_daily where code like '6324%'"); log("## us_daily 6324*: " + str(cur.fetchone()))
cur.execute("select trade_date,open,high,low,close,volume,amount,change_pct,listed_shares,collected_at from us_daily where code='6324.JP' order by trade_date desc limit 3")
for r in cur.fetchall(): log("  6324.JP daily: " + str(r))
cur.execute("select trade_date,open,high,low,close,volume,amount,change_pct from us_daily where code='6324.JP' order by trade_date asc limit 2")
for r in cur.fetchall(): log("  6324.JP daily first: " + str(r))
cur.execute("select count(*) from us_daily where code='6324.JP' and trade_date='2026-12-30' and volume>0"); log("## 6324.JP 2026-12-30 row ok: " + str(cur.fetchone()))
cur.execute("select base_date,rght_type,cash_per_share,ccy from us_rights where code='6324.JP' order by base_date desc limit 5"); log("## us_rights 6324.JP: " + str(cur.fetchall()))
cur.execute("select count(*) from us_daily where code like '6324.T'"); log("## us_daily 6324.T rows (duplicate check): " + str(cur.fetchone()))

cur.execute("select count(*) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE' and d.trade_date=(select max(trade_date) from us_daily d2 join us_master m2 on m2.code=d2.code where m2.kis_excd='TSE')")
log("## TSE rows on latest date: " + str(cur.fetchone()))
cur.execute("select max(trade_date) from us_daily d join us_master m on m.code=d.code where m.kis_excd='TSE'"); log("## TSE max trade_date: " + str(cur.fetchone()))
cur.execute("select pg_size_pretty(pg_database_size(current_database()))"); log("## DB size: " + str(cur.fetchone()))
open("jp_verify.md", "w", encoding="utf-8").write("\n".join(OUT))
