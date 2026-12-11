import os, psycopg2, collections, statistics as S
from psycopg2.extras import Json
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor()
# 1) 전략 저장값: 무게 하한 0.5
c.execute("select version,params from auto_strategies where id='pullback-default'"); v,p=c.fetchone(); old=p.get('pbWMin')
if old!=0.5:
    p['pbWMin']=0.5; v+=1
    c.execute("update auto_strategies set params=%s,version=%s,updated_at=now() where id='pullback-default'",(Json(p),v))
    c.execute("insert into auto_strategy_versions(strategy_id,version,params,changed,who,at) values('pullback-default',%s,%s,%s,%s,now())",(v,Json(p),Json([{'key':'pbWMin','from':old,'to':0.5}]),'claude')); c0.commit()
c.execute("select version,params->>'pbWMin',params->>'pbRef' from auto_strategies where id='pullback-default'"); st=c.fetchone()
# 2) 백테스트
c.execute("select code,security_type from stocks"); TY=dict(c.fetchall())
c.execute("select code,trade_date,open,high,low,close,trade_amount,weight_per_share,market_cap from daily_price where extract(dow from trade_date) not in (0,6) order by code,trade_date")
H=collections.defaultdict(list)
for code,d,o,h,l,cl,a,w,mc in c.fetchall():
    if TY.get(code)!='STOCK': continue
    r=dict(d=d,o=float(o or 0),h=float(h or 0),l=float(l or 0),c=float(cl or 0),a=float(a or 0),w=float(w or 0),mc=float(mc or 0))
    if H[code] and H[code][-1]['d']==d: H[code].pop()
    H[code].append(r)
import datetime as dt
FR,TO=dt.date(2026,7,1),dt.date(2026,11,30); COST=0.25; WMIN=0.5; MAXAGE=63
def run(shape):
    ev={'A':[],'B':[]}
    for code,h in H.items():
        n=len(h)
        if n<40: continue
        for i in range(10,n):
            x=h[i]
            if not(x['o']>0 and x['w']>=WMIN): continue
            if shape:
                if not(x['c']>x['o'] and x['h']>x['l'] and x['a']>=500e8): continue
                if (x['c']-x['o'])/x['o']*100<10 or (x['c']-x['l'])/(x['h']-x['l'])*100<70: continue
                prev=h[max(0,i-20):i]; 
                if x['a']<4*sum(y['a'] for y in prev)/len(prev): continue
            R=x['c']; armed=False; first={}
            for t in range(i+1,min(n-1,i+MAXAGE)):
                y=h[t]
                if y['c']<R: armed=True
                if t-i<2: continue
                if sum(1 for j in range(t) if j!=i and h[j]['w']>x['w'])>=2: break   # 그 시점에 1·2위일이 아니게 되면 관찰 종료
                if y['mc']<1000e8 or not(FR<=y['d']<=TO): 
                    if armed and y['c']>=R*1.01 and 'A' not in first: pass
                    continue
                ma=sum(z['c'] for z in h[t-20:t])/20
                if armed and 'A' not in first and R*1.01<=y['c']<=R*1.06: first['A']=t
                if armed and 'B' not in first and ma<=y['c']<=ma*1.06 and h[t-1]['c']<sum(z['c'] for z in h[t-21:t-1])/20: first['B']=t
                if y['c']>R*1.06 and 'A' not in first: break
                if 'A' in first and 'B' in first: break
            for k,t in first.items():
                if t+10>=n: continue
                ent=h[t]['c']
                rets={d:(h[t+d]['c']/ent-1)*100-COST for d in (1,3,5,10)}
                mx=max(h[t+j]['h'] for j in range(1,11))/ent*100-100
                ex=next(((h[t+j]['c']/ent-1)*100-COST for j in range(1,11) if h[t+j]['c']<=ent*0.95),rets[10])
                ev[k].append(dict(code=code,i=i,t=t,rets=rets,mx=mx,ex=ex,gap=(ent/R-1)*100,d=h[t]['d']))
    return ev
O=[f"# 눌림목 재검증 — 무게 하한 50%, 종목별 무게 1·2위 봉, 신호 {FR}~{TO}", f"- 전략 저장값: v{st[0]} pbWMin={st[1]} pbRef={st[2]}", "- 기준봉=그 시점까지 종목의 무게 1·2위일(무게≥0.5)·시총≥1000억·기준가=그 봉 종가·63거래일 이내. A=눌림 후 종가가 R+1%~+6% / B=눌림 후 20일 평균 돌파(직전 20일 평균 종가, +6% 이내, 첫 날). 신호=종가·진입=신호일 종가·비용 0.25%·스마트머니 미적용·+10일 데이터가 있는 신호만","" ]
for shape,nm in ((False,"모양 조건 없이 무게 1·2위 봉만"),(True,"무게 1·2위 + 양봉 +10%·종가상단70%·500억·20일평균 4배")):
    ev=run(shape); O+= [f"## {nm}","| 방식 | 신호 | 종목 | +1일 | +3일 | +5일 | +10일 | 10일 승률 | 10일내 최고 | 손절−5% 반영 | +10일 중앙값 |","|---|---|---|---|---|---|---|---|---|---|---|"]
    for k,lab in (('A','A R+1%~+6%'),('B','B 20일평균')):
        e=ev[k]
        if not e: O.append(f"| {lab} | 0 |"); continue
        f=lambda d:f"{S.mean(x['rets'][d] for x in e):+.2f}%"
        O.append(f"| {lab} | {len(e)} | {len({x['code'] for x in e})} | {f(1)} | {f(3)} | {f(5)} | {f(10)} | {sum(x['rets'][10]>0 for x in e)/len(e)*100:.0f}% | {S.mean(x['mx'] for x in e):+.1f}% | {S.mean(x['ex'] for x in e):+.2f}% | {S.median(x['rets'][10] for x in e):+.2f}% |")
    a={(x['code'],x['i']):x for x in ev['A']}; b={(x['code'],x['i']):x for x in ev['B']}; both=[k for k in a if k in b]
    if both: O.append(f"- A·B 둘 다 난 기준봉 {len(both)}건: +10일 A {S.mean(a[k]['rets'][10] for k in both):+.2f}% / B {S.mean(b[k]['rets'][10] for k in both):+.2f}%")
    bl=[x for x in ev['B'] if x['gap']<0]; O.append(f"- B 중 R 아래 진입 {len(bl)}/{len(ev['B'])}")
    # 월별 A
    mm=collections.defaultdict(list)
    for x in ev['A']: mm[x['d'].strftime('%m')].append(x['rets'][10])
    O.append("- A 월별 +10일 평균: "+" · ".join(f"{m}월 {S.mean(v):+.1f}%({len(v)})" for m,v in sorted(mm.items()))); O.append("")
open("pb_top2.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
