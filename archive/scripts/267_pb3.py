import os, psycopg2, re
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 점검3"]
c.execute("select table_name from information_schema.tables where table_schema='public' and (table_name like '%strateg%' or table_name like 'auto_%' or table_name like 'intraday%')"); T=[r[0] for r in c.fetchall()]; O.append(str(T))
for t in T:
    try:
        c.execute(f"select * from {t} limit 400"); cols=[d[0] for d in c.description]
        for r in c.fetchall():
            s=str(r)
            if 'pbWMin' in s or 'pullback' in s:
                O.append(f"[{t}] "+str(dict(zip(cols,r)))[:120])
                O.append("  "+str(re.findall(r"'?\"?(pb\w+)\"?'?: ?([^,}]+)",s))[:700])
    except Exception as e: O.append(f"{t}: {e}"); c.connection.rollback()
open("pb3.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
