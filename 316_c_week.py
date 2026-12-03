import os, psycopg2, statistics as st, collections
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("""select d.trade_date::text,d.code,d.name,d.stage,d.fails,(d.v->>'price')::float px,(d.v->>'amtRatio')::float ar,(d.v->>'minAmt')::float ma,p.close::float cl,p.change_pct::float chg
 from auto_diag d join daily_price p on p.code=d.code and p.trade_date=d.trade_date
 where d.strategy_id='ignite-default' and d.trade_date>='2026-11-30' and (d.v->>'price') is not null""")
R=c.fetchall(); o=["rows %d"%len(R)]
c.execute("select trade_date::text,count(*) from auto_diag where strategy_id='ignite-default' and trade_date>='2026-11-30' group by 1 order by 1"); o.append("diag/일: "+str(c.fetchall()))
def cls(r):
    d,code,name,stage,f,px,ar,ma,cl,chg=r; f=f or []
    if stage=='pass' or not f: return 'A 통과(매수후보)'
    ratio=any(x.startswith('거래대금') and '배' in x for x in f); others=[x for x in f if not (x.startswith('거래대금') and '배' in x)]
    if ratio and not others: return 'B 배수만 탈락'
    if ratio: return 'C 배수+다른 조건 탈락'
    return 'D 배수 외 조건 탈락'
G=collections.defaultdict(list)
for r in R:
    if not r[5] or not r[8]: continue
    G[cls(r)].append((r[0],r[2],(r[8]/r[5]-1)*100,r[9]))
def s(L):
    v=[x[2] for x in L]; 
    return "n=%d 평균 %+.2f%% 중앙 %+.2f%% 상승비율 %d%% | 마감등락 평균 %+.1f%%"%(len(v),sum(v)/len(v),st.median(v),100*sum(1 for x in v if x>0)/len(v),sum(x[3] for x in L)/len(L))
for k in sorted(G): o.append(k+": "+s(G[k]))
o.append("--- 일자별 통과 vs 배수만 탈락")
for k in ('A 통과(매수후보)','B 배수만 탈락'):
    for d in sorted({x[0] for x in G[k]}):
        L=[x for x in G[k] if x[0]==d]; o.append(f"{k[:1]} {d}: "+s(L))
o.append("--- 통과 종목")
for x in sorted(G['A 통과(매수후보)']): o.append("%s %s 포착가→종가 %+.1f%% (마감 %+.1f%%)"%x)
o.append("--- 배수만 탈락 종목(포착가→종가 상위/하위)")
for x in sorted(G['B 배수만 탈락'],key=lambda z:-z[2])[:12]: o.append("%s %s %+.1f%% (마감 %+.1f%%)"%x)
# 실제 C 매수
c.execute("select created_at at time zone 'Asia/Seoul',code,name,price,filled_qty from paper_orders where side='buy' and origin like 'auto:ignite%%' and created_at>='2026-11-29' order by 1")
o.append("--- C 실제 매수"); 
for r in c.fetchall(): o.append(str(r))
open("c_week.md","w").write("\n".join(o))
