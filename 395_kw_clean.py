import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
def stat(tag):
    cur.execute("select count(*),count(distinct code),pg_size_pretty(pg_total_relation_size('public.kiwoom_accounts')) from public.kiwoom_accounts");o.append(f"{tag}: {cur.fetchone()}")
stat("전")
cur.execute("select count(*),count(distinct code) from public.kiwoom_accounts where code not in (select code from public.stocks)");o.append(f"삭제 대상(stocks에 없음): {cur.fetchone()}")
cur.execute("select count(*) from public.stocks");o.append(f"stocks 종목수 {cur.fetchone()[0]}")
cur.execute("delete from public.kiwoom_accounts where code not in (select code from public.stocks)");o.append(f"삭제 {cur.rowcount}행")
cur.execute("vacuum full public.kiwoom_accounts")
stat("후")
cur.execute("select max(snap_date) from public.kiwoom_accounts") if False else None
open("395_kw_clean.md","w").write("\n".join(o))
