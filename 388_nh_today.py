import os,json,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.autocommit=True;cur=c.cursor()
o=[]
cur.execute("select column_name from information_schema.columns where table_name in ('auto_runs','auto_diag') order by table_name,ordinal_position");o.append(str([r[0] for r in cur.fetchall()]))
cur.execute("select trade_date,strategy_id,status,length(payload::text) from public.auto_runs where trade_date>='2026-12-08' and strategy_id like 'newhigh%' order by trade_date")
o.append(str(cur.fetchall()))
cur.execute("select trade_date,payload from public.auto_runs where strategy_id='newhigh-default' and trade_date>='2026-12-10'")
for d,p in cur.fetchall():
    t=json.dumps(p,ensure_ascii=False)
    o.append(f"## {d} keys={list(p.keys()) if isinstance(p,dict) else type(p)} len={len(t)}")
    for k,v in (p.items() if isinstance(p,dict) else []):
        s=json.dumps(v,ensure_ascii=False); o.append(f"- {k}: {s[:600]}")
    for nm in ("지니언스","삼현","안랩","라온시큐어","아이크래프트"):
        i=t.find(nm)
        o.append(f"[{nm}] "+(t[max(0,i-150):i+500] if i>=0 else "없음"))
open("388_nh_today.md","w").write("\n".join(o))
