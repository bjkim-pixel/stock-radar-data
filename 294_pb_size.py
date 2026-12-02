import os, psycopg2, psycopg2.extras, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
c.execute("select trade_date,strategy_id,payload->'stat' st from auto_runs where strategy_id like 'pullback%%' or strategy_id like 'intraday-pb%%' order by trade_date desc limit 12")
o=[f"{r['trade_date']} {r['strategy_id']} {json.dumps(r['st'],ensure_ascii=False)[:260]}" for r in c.fetchall()]
c.execute("select distinct strategy_id from auto_runs order by 1"); o.append("전략 id: "+", ".join(r["strategy_id"] for r in c.fetchall()))
open("pb_size.md","w").write("\n".join(o) or "없음")
