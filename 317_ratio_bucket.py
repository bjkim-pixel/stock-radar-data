import os, psycopg2, statistics as st, collections
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("""select d.trade_date::text,d.name,d.fails,(d.v->>'price')::float px,(d.v->>'amtRatio')::float ar,p.close::float cl
 from auto_diag d join daily_price p on p.code=d.code and p.trade_date=d.trade_date
 where d.strategy_id='ignite-default' and d.trade_date>='2026-11-30' and (d.v->>'price') is not null and (d.v->>'amtRatio') is not null""")
B=collections.defaultdict(list)
for dt,n,f,px,ar,cl in c.fetchall():
    f=f or []; oth=[x for x in f if not (x.startswith('거래대금') and '배' in x)]
    if oth or not px: continue   # 배수 외 조건은 모두 통과한 종목만
    k='<0.5' if ar<.5 else '0.5~1' if ar<1 else '1~1.5' if ar<1.5 else '1.5~2' if ar<2 else '2+(통과)'
    B[k].append(((cl/px-1)*100,dt))
o=[]
for k in ['<0.5','0.5~1','1~1.5','1.5~2','2+(통과)']:
    L=B.get(k,[]); 
    if L:
        v=[x[0] for x in L]; o.append("%s: n=%d 평균 %+.2f%% 중앙 %+.2f%% 상승 %d%% | 12/02 %d건 12/03 %d건"%(k,len(v),sum(v)/len(v),st.median(v),100*sum(1 for x in v if x>0)/len(v),sum(1 for x in L if x[1]=='2026-12-02'),sum(1 for x in L if x[1]=='2026-12-03')))
    else: o.append(k+": 0건")
open("ratio_bucket.md","w").write("\n".join(o))
