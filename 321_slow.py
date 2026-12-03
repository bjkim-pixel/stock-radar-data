import os, psycopg2, psycopg2.extras, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
o=[]
c.execute("select max(trade_date)::text d from daily_price"); D=c.fetchone()["d"]; o.append("D="+D)
c.execute("""select p.code,s.name,p.open::float o,p.high::float h,p.close::float c,p.change_pct::float chg,p.trade_amount::float a,p.market_cap::float mc
 from daily_price p join stocks s on s.code=p.code where p.trade_date=%s and p.change_pct>=10 and s.security_type='STOCK' order by p.change_pct desc""",(D,))
G=c.fetchall(); o.append(f"+10%이상 일반종목 {len(G)}")
codes=[g["code"] for g in G]
c.execute("select code,hour,open::float o,high::float h,low::float l,close::float c,volume::float v from intraday_hourly where trade_date=%s and code=any(%s) order by code,hour",(D,codes))
H={}
for r in c.fetchall(): H.setdefault(r["code"],[]).append(r)
c.execute("select strategy_id,code,stage,fails,v,best_at,pass_at,pass_px from auto_diag where trade_date=%s and code=any(%s) and strategy_id in ('intraday-default','ignite-default')",(D,codes))
Dg={}
for r in c.fetchall(): Dg.setdefault(r["code"],{})[r["strategy_id"]]=r
c.execute("select id,params from auto_strategies where id in ('intraday-default','ignite-default')")
for r in c.fetchall():
    P=r["params"]; o.append("PARAMS "+r["id"]+" "+json.dumps({k:P[k] for k in P if any(t in k.lower() for t in ('cttr','surge','rise','chg','gap','amt','window','win','from','to','start','end','hi','pull','open'))},ensure_ascii=False)[:900])
for g in G:
    b=H.get(g["code"],[])
    prev=g["c"]/(1+g["chg"]/100); op=g["o"] or (b[0]["o"] if b else None)
    gap=(op/prev-1)*100 if op else None
    if not b: o.append(f"ROW {g['code']} {g['name']} chg={g['chg']:.1f} 시간봉없음"); continue
    cl=[x["c"] for x in b]; hrs=[x["hour"] for x in b]
    r9=(b[0]["c"]/op-1)*100 if op else None
    r10=None
    for x in b:
        if x["hour"]==10: r10=(x["c"]/op-1)*100
    hi=max(b,key=lambda x:x["h"]); 
    path=" ".join(f"{x['hour']}:{(x['c']/prev-1)*100:+.0f}" for x in b if x["hour"]<=15)
    dg=Dg.get(g["code"],{}); 
    def d(s):
        x=dg.get(s)
        if not x: return "기록없음"
        return f"{x['stage']}|{';'.join(x['fails'] or [])[:90]}|best{str(x['best_at'])[11:16]}|pass{str(x['pass_at'])[11:16]}"
    o.append(f"ROW {g['code']} {g['name']} chg={g['chg']:.1f} gap={gap:+.1f} 9시말={r9:+.1f}(시가대비) 10시말={r10 if r10 is None else round(r10,1)} 고가봉={hi['hour']}시 amt={g['a']/1e8:.0f}억 | 전일대비경로 {path} | A:{d('intraday-default')} | C:{d('ignite-default')}")
open("slow.md","w").write("\n".join(o))
