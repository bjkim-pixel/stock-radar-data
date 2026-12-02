import os, psycopg2, psycopg2.extras, json
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
o=[]
def q(sql,a=()):
    c.execute(sql,a); return c.fetchall()
cols=lambda t:[r["column_name"] for r in q("select column_name from information_schema.columns where table_name=%s",(t,))]
o.append("paper_orders: "+",".join(cols("paper_orders")))
o.append("paper_positions: "+",".join(cols("paper_positions")) if cols("paper_positions") else "no paper_positions")
rows=q("select * from paper_orders where created_at>=current_date-interval '4 days' order by created_at")
o.append(f"## 주문 {len(rows)}건 (최근 4일)")
for r in rows:
    d={k:(str(v)[:260]) for k,v in r.items() if k in("created_at","code","name","side","qty","avg_price","price","reason","strategy_id","sid","tag","pnl","plan","status")}
    o.append(json.dumps(d,ensure_ascii=False))
o.append("## 지수 최근 5일")
for r in q("select * from index_daily order by trade_date desc limit 10") if cols("index_daily") else []:
    o.append(json.dumps({k:str(v) for k,v in r.items()},ensure_ascii=False)[:300])
codes=sorted({r["code"] for r in rows})
o.append("## 종목 일봉(최근 4일)")
for r in q("select trade_date,code,open,high,low,close,change_pct from daily_price where code=any(%s) and trade_date>=current_date-interval '8 days' order by code,trade_date",(codes,)):
    o.append(f"{r['trade_date']} {r['code']} o{r['open']} h{r['high']} l{r['low']} c{r['close']} {r['change_pct']}")
open("a_stops.md","w").write("\n".join(o))
