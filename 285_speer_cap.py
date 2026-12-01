import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select params from auto_strategies where id='intraday-default'"); p=c.fetchone()[0]
O=["A params: "+json.dumps({k:p.get(k) for k in ('capMinEok','capMaxEok','amtMinEok','openRiseMax','cttrMin','flowForeign','flowInst','flowProgram','smx','maAbove120','maTrend','kwOn','kwMax','selector')},ensure_ascii=False)]
c.execute("select * from v_screener where code='347700'")
cols=[d[0] for d in c.description]; r=c.fetchone()
if r:
    d=dict(zip(cols,r)); O.append("screener: "+json.dumps({k:d.get(k) for k in ('name','market_cap','security_type','sector','trade_date','close','is_new_high') if k in d},ensure_ascii=False,default=str))
c.execute("select market_cap from stocks where code='347700'") if False else None
open("speer_cap.md","w",encoding="utf-8").write("\n".join(O))
