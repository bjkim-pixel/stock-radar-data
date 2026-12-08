import os,json,re,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=["# ignite days"]
cur.execute("select trade_date,status,payload::text from public.auto_runs where strategy_id='ignite-default' and trade_date>='2026-11-20' order by trade_date")
for d,st,p in cur.fetchall():
    j=json.loads(p);lg=j.get("log",[])
    sel=[l["text"] for l in lg if l.get("k") in("select","round")]
    orders=[l["text"][:60] for l in lg if l.get("k")=="order"]
    mx=0;pas=0
    for t in sel:
        m=re.search(r"기본조건 (\d+) → 수급 통과 (\d+)",t)
        if m:mx=max(mx,int(m.group(1)));pas+=int(m.group(2))
    o.append("%s %s keys=%s | rounds=%d 기본조건최대=%d 수급통과합=%d 주문=%d %s"%(d,st,list(j.keys())[:12],len(sel),mx,pas,len(orders),orders[:3]))
cur.execute("select payload::text from public.auto_runs where strategy_id='ignite-default' and trade_date='2026-12-08'")
j=json.loads(cur.fetchone()[0])
for k in j:
    if k!="log":o.append("\n## "+k+": "+json.dumps(j[k],ensure_ascii=False)[:2500])
open("368_ignite_days.md","w").write("\n".join(o))
