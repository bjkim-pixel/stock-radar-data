import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# db shrink"]
def size():
    cur.execute("select pg_database_size(current_database())/1024/1024");return cur.fetchone()[0]
o.append("전: %d MB"%size())
cur.execute("select max(trade_date) from public.daily_price");mx=cur.fetchone()[0];o.append("기준 최신일 %s"%mx)
cur.execute("delete from public.gap_open where trade_date < %s::date - 92",(mx,));o.append("gap_open 삭제 %d행"%cur.rowcount)
cur.execute("delete from public.kiwoom_accounts where snap_date < '2026-11-01'");o.append("kiwoom_accounts 삭제 %d행"%cur.rowcount)
for ix in ("gap_open_d_g","idx_price_date","idx_flow_date","idx_metrics_date"):
    cur.execute("drop index if exists public.%s"%ix);o.append("인덱스 제거 "+ix)
for t in ("gap_open","kiwoom_accounts","us_daily","daily_program","signals","f13_holding","daily_metrics","daily_price","daily_flow"):
    cur.execute("vacuum full public.%s"%t);o.append("vacuum full "+t)
cur.execute("select count(*),min(trade_date) from public.gap_open");o.append("gap_open 남음 %s"%(cur.fetchone(),))
cur.execute("select count(*),min(snap_date) from public.kiwoom_accounts");o.append("kiwoom 남음 %s"%(cur.fetchone(),))
cur.execute("notify pgrst, 'reload schema'")
o.append("후: %d MB"%size())
open("373_db_shrink.md","w").write("\n".join(o))
