import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select payload from review_daily where trade_date='2026-12-01'"); p=c.fetchone()[0]
json.dump(p, open("review_payload.json","w"), ensure_ascii=False)
O=[f"top={len(p['top'])} bytes={len(json.dumps(p,ensure_ascii=False))}"]
for r in p['top'][:2]:
    O.append(f"## {r['name']} {r['chg']}%")
    for L in 'ACD':
        O.append(f"[{L}] {r['s'][L]['k']}")
        for z in r['chk'][L]: O.append(f"  {z['ok']} | {z['lab']} | {z['rule']} | {z['val']} | {z['why']}")
open("review_dump.md","w",encoding="utf-8").write("\n".join(O))
