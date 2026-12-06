import os,time,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# gap timing"]
cur.execute("show statement_timeout");o.append("default timeout "+str(cur.fetchone()))
cur.execute("select rolname,rolconfig from pg_roles where rolname in ('anon','authenticated','authenticator')");o.append(str(cur.fetchall()))
for q in ["select count(*) from public.v_gap_open where trade_date>='2026-11-05'",
 "select code,trade_date,gap_pct from public.v_gap_open where gap_pct>=5 and gap_pct<=30 and trade_date>='2026-06-05' order by gap_pct desc,trade_date desc limit 1000",
 "select code,trade_date,gap_pct from public.v_gap_open where gap_pct>=5 and gap_pct<=30 and trade_date>='2026-06-05' order by gap_pct desc,trade_date desc limit 1000 offset 1000",
 "select code,trade_date from public.record_wt where rk=1 and trade_date>='2026-06-05' limit 1000"]:
    t=time.time()
    try:
        cur.execute("set role authenticated");cur.execute("set statement_timeout='60s'");cur.execute(q);n=len(cur.fetchall());o.append("%.2fs rows=%d  %s"%(time.time()-t,n,q[:70]))
    except Exception as e:
        o.append("ERR %s %s"%(str(e)[:120],q[:60]))
    cur.execute("reset role")
open("360_gap_time.md","w").write("\n".join(o))
