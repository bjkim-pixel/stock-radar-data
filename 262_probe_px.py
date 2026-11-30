import os, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 점검"]
c.execute("select trade_date,close,change_pct,volume from daily_price where code='010170' order by 1 desc limit 6"); O+= [f"- {r}" for r in c.fetchall()]
c.execute("select trade_date,count(*),count(*) filter (where change_pct=0) from daily_price where trade_date>='2026-11-25' group by 1 order by 1"); O+=[f"- {r}" for r in c.fetchall()]
c.execute("select code,name,security_type,is_active from stocks where code !~ '^[0-9A-Z]{6}$' limit 20"); O+=[f"- 이상 코드 {r}" for r in c.fetchall()]
c.execute("select count(*) from stocks where code !~ '^[0-9A-Z]{6}$'"); O.append(f"- 이상 코드 수 {c.fetchone()}")
open("probe_px.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
