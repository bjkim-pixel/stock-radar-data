import sys, os, runpy, json, psycopg2
sys.argv = ["286_review.py", "--date", "2026-12-03", "--no-ai", "--report", "rv_run.md"]
runpy.run_path("286_review.py", run_name="__main__")
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor()
cur.execute("select payload from review_daily where trade_date='2026-12-03'")
P = cur.fetchone()[0]; B = P.get("bought") or []
L = [f"- 매수 {len(B)}건, 손실 {sum(1 for b in B if (b.get('ret') or 0) < 0)}건"]
for b in B:
    L.append(f"* {b['letter']} {b.get('sname')} {b['name']} 수익률 {b.get('ret')} 주문 {b.get('at')} 점수 {b.get('score')}")
    for r in (b.get("reasons") or [])[:5]: L.append(f"    - {r}")
    L.append(f"    chk={json.dumps(b.get('chk'), ensure_ascii=False)[:200]}")
open("rv_bought.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L))
