import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select payload from review_daily where trade_date='2026-12-03'"); P=c.fetchone()[0]
o=["hTypes "+json.dumps(P["summary"].get("hTypes"),ensure_ascii=False)]
for r in P["top"]:
    h=r.get("hourly")
    if h: o.append(f"{r['name']} {r['chg']:+.1f}% | {h['type']} | gap {h['gap']} r1 {h['r1']} jump {h['jump']}@{h['jumpAt']} tot {h['tot']} | 10시 {h['p10']} 11시 {h['p11']} 12시 {h['p12']} 13시 {h['p13']}")
    else: o.append(f"{r['name']} {r['chg']:+.1f}% | 시간봉 분석 없음(매수 {r['caught']})")
open("rvc.md","w").write("\n".join(o))
