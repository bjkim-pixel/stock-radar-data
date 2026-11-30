import os, psycopg2
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor()
c.execute("update stocks set is_active=false where code !~ '^[0-9A-Z]{6}$' and is_active")
n=c.rowcount; c0.commit()
c.execute("select count(*) from stocks where code !~ '^[0-9A-Z]{6}$' and is_active")
open("badfix.md","w").write(f"비활성화 {n}건, 남은 활성 이상코드 {c.fetchone()[0]}"); print(n)
