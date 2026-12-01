import os, psycopg2, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 일지 구조"]
c.execute("select strategy_id,count(*),min(trade_date),max(trade_date),sum(n_pos),round(sum(net)) from auto_journal group by 1 order by 1"); O.append(str(c.fetchall()))
c.execute("select payload from auto_journal where strategy_id='intraday-default' and n_pos>0 order by trade_date desc limit 1"); p=c.fetchone()[0]
O.append("payload keys: "+str(list(p.keys()))); 
for k,v in p.items():
    if isinstance(v,list) and v: O.append(f"{k}[0]: "+json.dumps(v[0],ensure_ascii=False)[:700])
for t in ('paper_orders','paper_fills','paper_positions'):
    c.execute("select column_name from information_schema.columns where table_name=%s order by ordinal_position",(t,)); O.append(t+": "+", ".join(r[0] for r in c.fetchall()))
open("jprobe.md","w",encoding="utf-8").write("\n".join(O)); print("ok")
