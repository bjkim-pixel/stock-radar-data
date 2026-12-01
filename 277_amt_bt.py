import os, psycopg2, collections, statistics as S, datetime as dt, itertools
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select code,security_type,is_active from stocks"); TY={r[0]:r for r in c.fetchall()}
c.execute("select code,trade_date,open,high,low,close,trade_amount,weight_per_share,market_cap from daily_price where extract(dow from trade_date) not in (0,6) order by code,trade_date")
H=collections.defaultdict(list)
for code,d,o,h,l,cl,a,w,mc in c.fetchall():
    if code not in TY or TY[code][1]!='STOCK': continue
    r=dict(d=d,o=float(o or 0),h=float(h or 0),l=float(l or 0),c=float(cl or 0),a=float(a or 0),w=float(w or 0),mc=float(mc or 0))
    if H[code] and H[code][-1]['d']==d: H[code].pop()
    H[code].append(r)
LAST=max(h[-1]['d'] for h in H.values()); FR=dt.date(2026,7,1); COST=0.25
ended=[k for k,h in H.items() if h[-1]['d']<LAST-dt.timedelta(days=10)]
DATES=sorted({x['d'] for h in H.values() for x in h})
def cands(h,P):
    out=[]
    for i in range(10,len(h)):
        x=h[i]
        if not(x['o']>0 and x['c']>x['o'] and x['h']>x['l'] and x['w']>=P['w'] and x['a']>=P['amt']*1e8): continue
        if (x['c']-x['o'])/x['o']*100<P['body'] or (x['c']-x['l'])/(x['h']-x['l'])*100<P['pos']: continue
        prev=h[max(0,i-20):i]
        if len(prev)<10 or x['a']<P['x']*sum(y['a'] for y in prev)/len(prev): continue
        out.append(i)
    return out

def sim(code,t,stop,tp,hold):
    h=H[code]; ent=h[t]['c']; n=len(h); mae=0
    for j in range(1,hold+1):
        if t+j>=n: y=h[n-1]; return dict(r=(y['c']/ent-1)*100-COST,ed=y['d'],mae=mae,open=True)
        y=h[t+j]; mae=min(mae,(y['l']/ent-1)*100)
        if tp and y['h']>=ent*(1+tp/100): return dict(r=max(tp,(y['o']/ent-1)*100 if y['o']>=ent*(1+tp/100) else tp)-COST,ed=y['d'],mae=mae)
        if stop and y['c']<=ent*(1-stop/100): return dict(r=(y['c']/ent-1)*100-COST,ed=y['d'],mae=mae)
    y=h[t+hold]; return dict(r=(y['c']/ent-1)*100-COST,ed=y['d'],mae=mae)
IDX={code:{x['d']:k for k,x in enumerate(h)} for code,h in H.items()}
def port(ev,res,N,start):
    eq=1.0; peak=1.0; mdd=0; pos=[]; ei=0; evs=[(H[c][t]['d'],c,t,r) for (c,t),r in zip(ev,res) if H[c][t]['d']>=start]
    taken=0; cash=1.0; 
    for d in [x for x in DATES if x>=start]:
        # 청산
        keep=[]
        for p in pos:
            if p['ed']<=d: cash+=p['size']*(1+p['r']/100)
            else: keep.append(p)
        pos=keep
        # 진입
        for e in [e for e in evs if e[0]==d]:
            if len(pos)>=N: break
            val=cash+sum(p['size']*H[p['code']][IDX[p['code']][d]]['c']/p['ent'] if d in IDX[p['code']] else p['size'] for p in pos)
            size=min(cash,val/N)
            if size<=0: continue
            cash-=size; pos.append(dict(code=e[1],ent=H[e[1]][e[2]]['c'],size=size,ed=e[3]['ed'],r=e[3]['r'])); taken+=1
        val=cash+sum(p['size']*(H[p['code']][IDX[p['code']][d]]['c']/p['ent'] if d in IDX[p['code']] else 1) for p in pos)
        peak=max(peak,val); mdd=min(mdd,val/peak-1)
    return (val-1)*100,mdd*100,taken

CAPMIN=3000e8
def mk(amt): return dict(w=0.5,body=8,pos=70,amt=amt,x=3)
def candsX(amt):
    return {code:cands(h,mk(amt)) for code,h in H.items()}
def entriesX(CAND,band_hi,maxage=30):
    ev=[]
    for code,h in H.items():
        cl=CAND[code]; n=len(h)
        for i in cl:
            R=h[i]['c']; armed=False
            for t in range(i+1,min(n-1,i+maxage)):
                y=h[t]
                if y['c']<R: armed=True
                if t-i<2: continue
                if sum(1 for j in cl if j!=i and 2<=t-j<=maxage and h[j]['w']>h[i]['w'])>=2: continue
                if y['mc']<CAPMIN: continue
                if armed and R*1.01<=y['c']<=R*(1+band_hi/100): ev.append((code,t)); break
                if armed and y['c']>R*(1+band_hi/100): break
    return sorted(ev,key=lambda e:H[e[0]][e[1]]['d'])
big=set()
for code,h in H.items():
    w=[x for x in h if FR<=x['d']<=LAST]
    if len(w)<30 or w[-1]['mc']<CAPMIN: continue
    mn=1e18;b=0
    for x in w:
        mn=min(mn,x['c']); b=max(b,x['c']/mn-1)
    if b>=1: big.add(code)
O=[f"# 눌림목 기준봉 거래대금 하한 비교 (v7: 무게0.5·몸통8%·위치70%·배수3·시총3000억·관찰30일·기준가 종가) · 데이터 끝 {LAST}",f"- 7~11월 시총3000억↑ 큰 상승(+100%) 종목 {len(big)}개","| 기준봉 거래대금 | 매수구간 | 청산 | 신호 | 종목 | 평균 | 승률 | 최악 | 7~11월 신호 | 7~11월 평균 | 5종목 전체 수익/낙폭 | 5종목 7~11월 | 큰상승 포착 |","|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
EX=[("손절-5%·익절+10%·63일",5,10,63),("손절-20%·익절+10%·63일",20,10,63)]
for amt in (500,300,200,100,50):
    CA=candsX(amt)
    for band in (6,3):
        ev=entriesX(CA,band)
        for nm,st,tp,hd in EX:
            res=[sim(c,t,st,tp,hd) for c,t in ev]
            if not res: continue
            a=[r['r'] for r in res]; p1=[r['r'] for (c,t),r in zip(ev,res) if H[c][t]['d']>=FR]
            pa=port(ev,res,5,dt.date(2025,9,1)); p7=port(ev,res,5,FR)
            cap=len({c for (c,t) in ev if H[c][t]['d']>=FR}&big)
            O.append(f"| {amt}억 | +{band}% | {nm} | {len(a)} | {len({c for c,t in ev})} | {S.mean(a):+.1f}% | {sum(v>0 for v in a)/len(a)*100:.0f}% | {min(a):+.0f}% | {len(p1)} | {(S.mean(p1) if p1 else 0):+.1f}% | {pa[0]:+.0f}% / {pa[1]:.0f}% | {p7[0]:+.0f}% / {p7[1]:.0f}% | {cap} |")
open("amt_bt.md","w",encoding="utf-8").write("\n".join(O)); print("ok")
