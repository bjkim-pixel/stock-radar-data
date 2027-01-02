# -*- coding: utf-8 -*-
"""임시 점검 2: 6324.JP 기존 행·jp 목록 코드 형식·us_daily 현황 (검증 후 삭제)"""
import os, json, psycopg2
OUT = []
def log(s=""):
    print(s, flush=True); OUT.append(str(s))
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()

cur.execute("select code,sym,name_ko,rnk from us_top_asia where excd='TSE' and code not like '%.T' order by rnk")
log("## us_top_asia TSE codes not *.T: " + str(cur.fetchall()))
cur.execute("select count(*) filter (where code like '%.T'), count(*) filter (where code like '%.JP') from us_top_asia where excd='TSE'")
log("## us_top_asia TSE suffix .T/.JP: " + str(cur.fetchone()))
cur.execute("select count(*) filter (where code like '%.T'), count(*) filter (where code like '%.JP') from us_master where kis_excd='TSE'")
log("## us_master TSE suffix .T/.JP: " + str(cur.fetchone()))

cur.execute("""select m.code,m.kis_sym,m.name_ko,m.name_en,m.is_etf,m.ccy,m.last,m.mkt_cap,m.updated_at,
  (select count(*) from us_daily d where d.code=m.code), (select min(trade_date) from us_daily d where d.code=m.code),
  (select max(trade_date) from us_daily d where d.code=m.code)
  from us_master m where m.code in ('6324.JP','4519.JP','4519.T','6762.T','9104.T','9107.T') order by m.code""")
log("## us_master interesting rows:")
for r in cur.fetchall(): log("  " + str(r))

cur.execute("select trade_date,open,high,low,close,volume,amount,change_pct from us_daily where code='6324.JP' order by trade_date desc limit 6")
log("## us_daily 6324.JP latest 6:")
for r in cur.fetchall(): log("  " + str(r))
cur.execute("select trade_date,close from us_daily where code='4519.JP' order by trade_date desc limit 3")
log("## us_daily 4519.JP latest 3: " + str(cur.fetchall()))

cur.execute("select code,kis_excd,kis_sym,name_en,name_ko,is_etf,ccy,sector,listed_shares,last,base,h52p,h52d,l52p,l52d,per,pbr,eps,bps,mkt_cap,krw_rate from us_master where code='6324.JP'")
r = cur.fetchone(); cols = "code kis_excd kis_sym name_en name_ko is_etf ccy sector listed_shares last base h52p h52d l52p l52d per pbr eps bps mkt_cap krw_rate".split()
log("## us_master 6324.JP detail:")
for k, v in zip(cols, r): log(f"  {k}: {v}")
cur.execute("select info from us_master where code='6324.JP'"); info = cur.fetchone()[0]
if isinstance(info, str): info = json.loads(info)
log("## 6324.JP info keys: " + str(list((info or {}).keys())) + " / si: " + str(list((info or {}).get('si', {}).keys()))[:500])
log("## 6324.JP si sample: " + json.dumps((info or {}).get('si', {}), ensure_ascii=False)[:1500])

cur.execute("select tab, payload from global_pack where tab in ('US','GL')")
for tab, p in cur.fetchall():
    if isinstance(p, str): p = json.loads(p)
    hits = []
    for k, it in (p.get("items") or {}).items():
        for x in (it.get("h") or []):
            if x.get("c") in ("6324.JP", "6324.T"): hits.append((k, x))
    log(f"## global_pack {tab} holdings with 6324: {hits[:10]}")
    ks = [k for k, v in (p.get("items") or {}).items() if v.get("c") == "6324.JP" or v.get("c") == "6324.T"]
    if ks: log(f"## global_pack {tab} items c=6324: {ks}")
cur.execute("select count(*) from us_top_asia"); log("## us_top_asia total: " + str(cur.fetchone()))
open("jp_probe2.md", "w", encoding="utf-8").write("\n".join(OUT))
