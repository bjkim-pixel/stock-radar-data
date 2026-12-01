import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 테마·섹터 데이터 점검"]
c.execute("select table_name,column_name from information_schema.columns where table_schema='public' and (column_name ilike '%theme%' or column_name ilike '%sector%' or column_name ilike '%industry%' or column_name ilike '%tag%' or table_name ilike '%theme%' or table_name ilike '%watch%') order by 1,ordinal_position")
by={}
for t,col in c.fetchall(): by.setdefault(t,[]).append(col)
for t,cols in by.items(): O.append(f"- {t}: {cols}")
for t in list(by):
    try:
        c.execute(f"select count(*) from {t}"); O.append(f"  · {t} 행수 {c.fetchone()[0]}")
    except Exception as e: c.connection.rollback()
c.execute("select id,name,kind,enabled from auto_strategies where enabled and not archived order by created_at"); O.append("활성 전략(순서): "+str(c.fetchall()))
c.execute("select * from stocks limit 1"); O.append("stocks 컬럼: "+str([d[0] for d in c.description]))
open("theme_probe.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
