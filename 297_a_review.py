import os, psycopg2, psycopg2.extras, json, collections
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(cursor_factory=psycopg2.extras.RealDictCursor)
o=[]
def q(sql,a=()):
    c.execute(sql,a); return c.fetchall()
o.append("origin 분포: "+str([dict(r) for r in q("select origin,count(*) n,min(created_at)::date d0 from paper_orders group by 1")]))
rows=q("select created_at at time zone 'Asia/Seoul' kst,code,name,side,qty,avg_price,reason,origin,plan from paper_orders where status='filled' and created_at>=current_date-interval '45 days' order by created_at")
pr={}
for r in q("select trade_date,code,open,high,low,close,change_pct from daily_price where trade_date>=current_date-interval '60 days'"):
    pr[(r['code'],r['trade_date'])]=r
dates=sorted({d for (_,d) in pr})
def prevday(code,d):
    ds=[x for x in dates if x<d]; return pr.get((code,ds[-1])) if ds else None
buys=collections.defaultdict(list); sells=collections.defaultdict(list)
for r in rows:
    (buys if r['side']=='buy' else sells)[r['code']].append(r)
res=[]
for code,bl in buys.items():
    for b in bl:
        sl=[s for s in sells[code] if s['kst']>b['kst']]
        qty=float(b['qty']);avg=float(b['avg_price']);rem=qty;pnl=0;first=None;last=None;rs=[]
        for s in sl:
            if rem<=0:break
            n=min(rem,float(s['qty']));pnl+=n*(float(s['avg_price'])-avg);rem-=n;rs.append(s['reason']);last=s['kst'];first=first or s['kst']
        d=b['kst'].date();p=pr.get((code,d));pv=prevday(code,d)
        res.append(dict(code=code,name=b['name'],o=b['origin'],t=str(b['kst'])[5:16],ret=round(pnl/(qty*avg)*100,2) if rem<=0.5 else None,exit=",".join(rs),days=(last.date()-d).days if last else None,
          prevchg=float(pv['change_pct']) if pv and pv['change_pct'] is not None else None,
          gap=round((avg/float(p['open'])-1)*100,1) if p else None,
          vs_hi=round((avg/float(p['high'])-1)*100,1) if p else None,
          dayrng=round((float(p['high'])/float(p['low'])-1)*100,1) if p else None,
          stop=round((float(b['plan']['stop'])/avg-1)*100,1) if isinstance(b['plan'],dict) and b['plan'].get('stop') else None))
res.sort(key=lambda x:x['t'])
for x in res: o.append(json.dumps(x,ensure_ascii=False))
open("a_review.md","w").write("\n".join(o))
