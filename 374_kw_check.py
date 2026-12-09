import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
cur.execute("select count(*),count(distinct snap_date),min(snap_date),max(snap_date),count(*) filter (where market is null) from public.kiwoom_accounts");r=cur.fetchone()
cur.execute("select pg_database_size(current_database())/1024/1024");m=cur.fetchone()[0]
open("374_kw_check.md","w").write("행 %s · 날짜 %s개 · %s~%s · 시장구분없음 %s\nDB %d MB"%(r+(m,)))
