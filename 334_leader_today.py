import os, psycopg2, psycopg2.extras, json
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L = []
cur.execute("select id, name, params->>'letter' l, params->>'execMode' em, enabled from auto_strategies where id in ('leader-default','newhigh-default') or name like '%주도주%'")
for r in cur.fetchall(): L.append(f"strategy {dict(r)}")
cur.execute("select * from auto_runs where trade_date=current_date and strategy_id in ('leader-default','newhigh-default')")
for r in cur.fetchall():
    p = r['payload'] or {}; L.append(f"run {r['strategy_id']} picks={[x.get('code') for x in p.get('picks') or []]} stat={json.dumps(p.get('stat'),ensure_ascii=False)[:300]} orders={list((p.get('orders') or {}).keys())}")
cur.execute("select strategy_id, count(*) n from auto_diag where trade_date=current_date and strategy_id in ('leader-default','newhigh-default') group by 1")
for r in cur.fetchall(): L.append(f"diag {dict(r)}")
open("leader_today.md","w",encoding="utf-8").write("\n".join(L)); print("\n".join(L))
