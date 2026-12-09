import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# db audit"]
def q(sql,label,n=40):
    o.append("\n## "+label)
    try:
        cur.execute(sql);rows=cur.fetchall();o.extend(" | ".join(str(x) for x in r) for r in rows[:n])
    except Exception as e:o.append("ERR "+str(e)[:200]);c.rollback() if not c.autocommit else None
q("""select c.relname,pg_size_pretty(pg_table_size(c.oid)) tbl,pg_size_pretty(pg_indexes_size(c.oid)) idx,s.n_live_tup live,s.n_dead_tup dead from pg_class c join pg_namespace n on n.oid=c.relnamespace left join pg_stat_user_tables s on s.relid=c.oid where n.nspname='public' and c.relkind in('r','m') order by pg_total_relation_size(c.oid) desc limit 25""","테이블/인덱스/행/dead")
q("select count(*),min(trade_date),max(trade_date),count(distinct trade_date) from public.gap_open","gap_open 범위")
q("select to_char(trade_date,'YYYY-MM'),count(*) from public.gap_open group by 1 order by 1","gap_open 월별")
q("select column_name,data_type from information_schema.columns where table_name='kiwoom_accounts' order by ordinal_position","kiwoom_accounts 컬럼")
q("select count(*),pg_size_pretty(sum(pg_column_size(k)::bigint)) from public.kiwoom_accounts k","kiwoom_accounts 행/크기")
q("select count(*),min(trade_date),max(trade_date) from public.daily_metrics","daily_metrics 범위")
q("""select a.attname,pg_size_pretty(sum(pg_column_size(m.*))::bigint) from public.daily_metrics m, (select 1) x, pg_attribute a where false group by 1""","skip")
q("select count(*) from information_schema.columns where table_name='daily_metrics'","daily_metrics 컬럼수")
q("select relname,pg_size_pretty(pg_total_relation_size(c.oid)) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind in('r','m') and relname ~ 'intraday|hourly|minute|live|push|log|snap' order by pg_total_relation_size(c.oid) desc","시간봉·로그류")
open("371_db_audit.md","w").write("\n".join(o))
