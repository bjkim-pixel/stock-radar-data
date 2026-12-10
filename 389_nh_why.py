import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
cur.execute("select trade_date,payload->'stat',payload->'log'->0->>'text' from public.auto_runs where strategy_id='newhigh-default' order by trade_date desc limit 6")
for r in cur.fetchall(): o.append(str(r)[:500])
for d in ("2026-12-08","2026-12-09","2026-12-10"):
    cur.execute("select count(*),count(*) filter (where high_period>0),count(*) filter (where high_period>0 and pct_from_high>=-15),count(*) filter (where high_period>0 and pct_from_high>=-15 and trade_amount>=1e9) from public.v_screener where trade_date=%s",(d,))
    o.append(f"v_screener {d}: total/high_period>0/-15%내/거래대금10억↑ = {cur.fetchall()}")
cur.execute("select trade_date,count(*) from public.v_screener where trade_date>='2026-12-01' group by 1 order by 1");o.append(str(cur.fetchall()))
cur.execute("select code,name,trade_date,close,high_period,pct_from_high,trade_amount,is_new_high from public.v_screener where name in ('지니언스','삼현','안랩','라온시큐어','엑스게이트','삼성E&A','하나금융지주') and trade_date>='2026-12-08' order by name,trade_date")
for r in cur.fetchall(): o.append(str(r))
cur.execute("select trade_date,name,stage,fails from public.auto_diag where strategy_id='newhigh-default' and trade_date>='2026-12-10' limit 30")
o.append("diag: "+str(cur.fetchall())[:1500])
open("389_nh_why.md","w").write("\n".join(o))
