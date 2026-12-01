import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 구조 점검"]
for t in ('intraday_positions','intraday_candidates','my_themes','sector_daily','stocks','auto_journal'):
    c.execute("select column_name,data_type from information_schema.columns where table_name=%s order by ordinal_position",(t,)); O.append(f"## {t}: "+", ".join(f"{a}:{b[:4]}" for a,b in c.fetchall()))
    try:
        c.execute(f"select count(*) from {t}"); O.append(f"행수 {c.fetchone()[0]}")
    except Exception as e: c.connection.rollback()
c.execute("select payload from my_themes where id='all'"); r=c.fetchone()
if r:
    th=r[0].get('themes',[]); O.append(f"테마 {len(th)}개: "+" | ".join(f"{t['name']}({len(t.get('codes',[]))}종목, 상승일 {t.get('dates')})" for t in th)[:900])
c.execute("select * from intraday_positions order by 1 desc limit 2"); cols=[d[0] for d in c.description]
for r in c.fetchall(): O.append(str(dict(zip(cols,r)))[:600])
c.execute("select * from sector_daily order by 1 desc limit 1"); cols=[d[0] for d in c.description]; O.append("sector_daily 예: "+str(dict(zip(cols,c.fetchone())))[:500])
open("struct.md","w",encoding="utf-8").write("\n".join(O)); print("ok")
