import os, psycopg2, psycopg2.extras
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L = []
cur.execute("select code,name,market,is_active,security_type from stocks where name like '%%엑스게이트%%' or name ilike '%%xgate%%'")
rows = cur.fetchall(); L.append(f"stocks {[dict(r) for r in rows]}")
for r in rows:
    cur.execute("select freq,period,is_est,src,sales,op_profit,net_income,eps from stock_earnings where code=%s order by freq,period", (r['code'],))
    ee = cur.fetchall(); L.append(f"{r['code']} earnings rows={len(ee)}")
    for e in ee: L.append("  " + str(dict(e)))
cur.execute("select count(*) n from stocks s where is_active and security_type='STOCK' and not exists(select 1 from stock_earnings e where e.code=s.code)")
L.append(f"활성 종목 중 실적 행이 전혀 없는 종목 수: {cur.fetchone()['n']}")
cur.execute("select code,name from stocks s where is_active and security_type='STOCK' and not exists(select 1 from stock_earnings e where e.code=s.code) order by code limit 30")
L.append("없는 종목: " + ", ".join(f"{r['name']}({r['code']})" for r in cur.fetchall()))
open("xgate_earn.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L))
