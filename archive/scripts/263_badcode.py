import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 이상 코드 종목 점검"]
c.execute("select code,name,security_type,is_active,first_seen,market from stocks where code !~ '^[0-9A-Z]{6}$' order by name")
bad=c.fetchall()
for r in bad:
    c.execute("select count(*),min(trade_date),max(trade_date) from daily_price where code=%s",(r[0],)); dp=c.fetchone()
    c.execute("select code,security_type,is_active from stocks where name=%s and code ~ '^[0-9A-Z]{6}$'",(r[1],)); same=c.fetchall()
    c.execute("select count(*) from daily_flow where code=%s",(r[0],)); fl=c.fetchone()[0]
    O.append(f"- {r} | 시세 {dp} | 수급 {fl} | 같은 이름 정상코드 {same}")
open("badcode.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
