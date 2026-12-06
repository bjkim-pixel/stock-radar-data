import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);cur=c.cursor()
o=["# pack probe\n"]
cur.execute("select tab,updated_at from global_pack");o.append(str(cur.fetchall()))
cur.execute("select tab,payload from global_pack")
for tab,p in cur.fetchall():
    if isinstance(p,str):p=json.loads(p)
    o.append("\n## "+tab+" as_of="+str(p.get("as_of")))
    for g in p.get("groups",[]):o.append("- %s | %s | %d keys: %s"%(g.get("id"),g.get("title") or g.get("name"),len(g.get("keys",[])),[ (p["items"].get(k) or {}).get("n") for k in g.get("keys",[])][:40]))
for t in ("krx_fut_daily","kis_short_daily","kis_credit_daily","market_investor_daily","market_investor_detail","program_trade_daily","semi_daily"):
    try:
        cur.execute(f"select count(*),min(trade_date),max(trade_date) from {t}");o.append("\n%s %s"%(t,cur.fetchone()))
    except Exception as e:
        c.rollback();o.append("\n%s ERR %s"%(t,str(e)[:80]))
cur.execute("select distinct market from market_investor_daily");o.append(str(cur.fetchall()))
cur.execute("select distinct code from kis_short_daily limit 30");o.append(str(cur.fetchall()))
cur.execute("select column_name from information_schema.columns where table_name='v_screener' order by ordinal_position");o.append(", ".join(x[0] for x in cur.fetchall()))
open("357_pack_probe.md","w").write("\n".join(o))
