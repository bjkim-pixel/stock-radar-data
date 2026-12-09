import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# audit2"]
def q(sql,label,n=60):
    o.append("\n## "+label)
    try:
        cur.execute(sql);o.extend(" | ".join(str(x) for x in r) for r in cur.fetchall()[:n])
    except Exception as e:o.append("ERR "+str(e)[:200])
q("select snap_date,count(*) from public.kiwoom_accounts group by 1 order by 1","kiwoom snap_date")
q("select stats_reset from pg_stat_database where datname=current_database()","stats_reset")
q("""select s.relname,s.indexrelname,s.idx_scan,pg_size_pretty(pg_relation_size(s.indexrelid)),i.indisunique or i.indisprimary uniq from pg_stat_user_indexes s join pg_index i on i.indexrelid=s.indexrelid where s.schemaname='public' and pg_relation_size(s.indexrelid)>1000000 order by pg_relation_size(s.indexrelid) desc""","큰 인덱스 사용횟수")
q("""select indexrelid::regclass,indrelid::regclass,pg_get_indexdef(indexrelid) from pg_index where indrelid::regclass::text in ('daily_price','daily_flow','daily_metrics','gap_open','us_daily','daily_program')""","인덱스 정의")
open("372_audit2.md","w").write("\n".join(o))
