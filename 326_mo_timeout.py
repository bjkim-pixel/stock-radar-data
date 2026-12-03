import os, psycopg2, time, json
con=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit=True; c=con.cursor(); o=[]
def q(sql,args=None):
    c.execute(sql,args); return c.fetchall()
o.append("view def head: "+q("select left(pg_get_viewdef('v_market_overview'::regclass),700)")[0][0].replace("\n"," "))
for t in ("daily_price","daily_flow","stocks","intraday_hourly","auto_diag","paper_fills"):
    try:
        r=q("select reltuples::bigint, pg_size_pretty(pg_total_relation_size(%s::regclass)) from pg_class where oid=%s::regclass",(t,t))[0]
        dead=q("select n_live_tup,n_dead_tup,last_autovacuum::text,last_autoanalyze::text from pg_stat_user_tables where relname=%s",(t,))
        o.append(f"{t}: ~{r[0]}행 {r[1]} | live/dead/lastVac/lastAn {dead}")
    except Exception as e: o.append(f"{t}: {e}")
o.append("rows since 2025-09-01: "+str(q("select count(*), count(distinct trade_date) from daily_price where trade_date>='2025-09-01' and close>0")[0]))
o.append("indexes daily_price/flow: "+str(q("select indexname from pg_indexes where tablename in ('daily_price','daily_flow')")))
o.append("role timeouts: "+str(q("select rolname, rolconfig from pg_roles where rolname in ('anon','authenticated','postgres','authenticator')")))
for role in ("postgres","anon"):
    try:
        c.execute("reset role"); 
        if role!="postgres": c.execute(f"set role {role}")
        c.execute("set statement_timeout='60s'")
        t0=time.time(); c.execute("explain (analyze, buffers, timing off) select * from v_market_overview order by trade_date asc")
        plan=[x[0] for x in c.fetchall()]; o.append(f"[{role}] {time.time()-t0:.2f}s"); o+=plan[:40]
    except Exception as e: o.append(f"[{role}] 오류 {e}")
c.execute("reset role")
o.append("active now: "+str(q("select pid,usename,state,now()-query_start as dur,left(query,110) from pg_stat_activity where state<>'idle' and pid<>pg_backend_pid() order by query_start limit 12")))
open("mo.md","w").write("\n".join(map(str,o)))
