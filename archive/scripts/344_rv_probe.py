# -*- coding: utf-8 -*-
"""344 복기 '오늘 산 종목' 개편용 구조 점검(읽기 전용) → rv344.md"""
import os, json, psycopg2, psycopg2.extras
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
L = []
def P(*a): L.append(" ".join(str(x) for x in a))
cur.execute("select max(trade_date)::text d from daily_price"); D = cur.fetchone()["d"]; P("D", D)
cur.execute("select id, name, params->>'letter' L, params->>'execMode' em, params->>'selector' sel, enabled from auto_strategies order by id"); S = {r["id"]: r for r in cur.fetchall()}
for r in S.values(): P("전략", r["id"], r["name"], r["L"], r["em"], r["sel"], r["enabled"])
cur.execute("select strategy_id, payload from auto_runs where trade_date=%s", (D,))
for r in cur.fetchall():
    p = r["payload"] or {}; o = p.get("orders") or {}
    P("\n## run", r["strategy_id"], "letter", p.get("letter"), "keys", sorted(p.keys())[:40], "picks", len(p.get("picks") or []), "orders", len(o))
    for code, v in list(o.items())[:2]:
        P(" order", code, json.dumps({k: (x if not isinstance(x, (dict, list)) else "…") for k, x in (v or {}).items()}, ensure_ascii=False)[:700])
        sn = (v or {}).get("snap") or {}
        P("  snap keys", list(sn.keys()), "checks", json.dumps(sn.get("checks"), ensure_ascii=False)[:600])
    for pk in (p.get("picks") or [])[:1]:
        P(" pick keys", sorted(pk.keys())); P(" pick.m", json.dumps(pk.get("m"), ensure_ascii=False)[:900]); P(" pick.reasons", json.dumps(pk.get("reasons"), ensure_ascii=False)[:900])
        P(" pick.ch", json.dumps(pk.get("ch"), ensure_ascii=False)[:300], " pick.pb", json.dumps(pk.get("pb"), ensure_ascii=False)[:300])
cur.execute("select order_id, code, side, price, qty, realized, reason, ts from paper_fills where ts >= %s::date - 1 order by ts", (D,))
for r in cur.fetchall(): P("fill", r["ts"], r["code"], r["side"], r["price"], r["qty"], r["realized"], r["reason"])
cur.execute("select id, code, side, reason, status, plan->>'tag' tag from paper_orders where created_at >= %s::date order by created_at limit 40", (D,))
for r in cur.fetchall(): P("ord", dict(r))
open("rv344.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L)[:300])
