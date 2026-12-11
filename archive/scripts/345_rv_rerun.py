# -*- coding: utf-8 -*-
"""345 복기 재생성(날짜 지정) + 결과 확인 — 286_review.py 를 --no-ai 로 다시 돌리고 오늘 산·판 종목 payload 를 보고서에 덤프 → rv345.md"""
import os, sys, json, subprocess, psycopg2, psycopg2.extras
D = os.environ.get("RV_DATE") or "2026-12-04"
p = subprocess.run([sys.executable, "286_review.py", "--date", D, "--no-ai", "--report", "rv_inner.md"], capture_output=True, text=True)
L = ["# 345 복기 재생성 " + D, "exit " + str(p.returncode), (p.stdout or "")[-2500:], (p.stderr or "")[-1500:]]
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("select payload from review_daily where trade_date=%s", (D,)); r = cur.fetchone()
P = (r or {}).get("payload") or {}
L.append(f"\n## bought {len(P.get('bought') or [])} · sold {len(P.get('sold') or [])}")
for b in (P.get("bought") or []):
    L.append(f"\n### {b['letter']} {b.get('sname')} · {b['name']} avg {b.get('avg')} close {b.get('close')} ret {b.get('ret')} kind {b.get('tabKind')} reasons {json.dumps(b.get('reasons'), ensure_ascii=False)[:600]}")
    for z in (b.get("tab") or []): L.append(f"  - [{z.get('ok')}] {z.get('lab')} | {z.get('rule')} | {z.get('val')} | {z.get('why') or ''} | {z.get('src') or ''}")
for x in (P.get("sold") or []): L.append(f"SOLD {json.dumps(x, ensure_ascii=False)}")
open("rv345.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L)[:400])
