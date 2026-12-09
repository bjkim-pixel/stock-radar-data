import os,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# db size"]
cur.execute("select pg_size_pretty(pg_database_size(current_database())), pg_database_size(current_database())/1024/1024");r=cur.fetchone();o.append("DB 전체: %s (%d MB)"%r)
cur.execute("select relname, pg_size_pretty(pg_total_relation_size(c.oid)), pg_total_relation_size(c.oid)/1024/1024 mb from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind in ('r','m') order by pg_total_relation_size(c.oid) desc limit 12")
o.append("\n## 큰 테이블 상위 12");o.extend("%s  %s"%(a,b) for a,b,_ in cur.fetchall())
cur.execute("select pg_size_pretty(sum(pg_total_relation_size(c.oid))) from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind in ('r','m')");o.append("\npublic 합계: %s"%cur.fetchone()[0])
open("370_db_size.md","w").write("\n".join(o))
