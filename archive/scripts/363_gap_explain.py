import os,time,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# explain"]
cur.execute("select pg_get_functiondef('public.is_owner()'::regprocedure)");o.append(cur.fetchone()[0][:600])
def run(q,label):
    t=time.time();cur.execute("explain (analyze,buffers) "+q);r=cur.fetchall();o.append("\n## %s %.2fs"%(label,time.time()-t));o.extend(x[0] for x in r[:25])
run("select code,trade_date,prev_close,open,close,gap_pct,oc_pct,trade_amount from public.gap_open where gap_pct>=5 and gap_pct<=30 and trade_date>='2026-11-05' and trade_date<='2026-12-04' order by gap_pct desc,trade_date desc limit 1000","gap 1개월 (RLS 우회)")
run("select code,trade_date,prev_close,open,close,gap_pct,oc_pct,trade_amount from public.gap_open where gap_pct>=5 and gap_pct<=30 and trade_date>='2026-06-05' and trade_date<='2026-12-04' order by gap_pct desc,trade_date desc limit 1000","gap 6개월")
run("select * from public.record_wt where rk=1 and trade_date>='2026-11-05' limit 1000","record_wt")
cur.execute("select count(*) from public.record_wt");o.append("record_wt rows %s"%cur.fetchone()[0])
open("363_gap_explain.md","w").write("\n".join(o))
