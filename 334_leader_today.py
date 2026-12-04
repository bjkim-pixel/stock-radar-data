import os, psycopg2, psycopg2.extras, json
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L = []
cur.execute("select id, name, params->>'letter' l, params->>'execMode' em, enabled from auto_strategies where id in ('leader-default','newhigh-default') or name like '%주도주%'")
for r in cur.fetchall(): L.append(f"strategy {dict(r)}")
cur.execute("select trade_date, strategy_id, updated_at, payload->'stat' st, jsonb_array_length(coalesce(payload->'picks','[]'::jsonb)) np, payload->'orders' o from auto_runs where trade_date=current_date and strategy_id in ('leader-default','newhigh-default')")
for r in cur.fetchall(): L.append(f"run {r['strategy_id']} upd={r['updated_at']} picks={r['np']} stat={json.dumps(r['st'],ensure_ascii=False)[:300]} orders={list((r['o'] or {}).keys())}")
cur.execute("select strategy_id, count(*), max(created_at) from auto_diag where trade_date=current_date and strategy_id in ('leader-default','newhigh-default') group by 1")
for r in cur.fetchall(): L.append(f"diag {dict(r)}")
open("leader_today.md","w",encoding="utf-8").write("\n".join(L)); print("\n".join(L))
