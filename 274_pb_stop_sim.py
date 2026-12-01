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
CS={'현재':dict(w=0.5,body=10,pos=70,amt=500,x=4),'배수3':dict(w=0.5,body=10,pos=70,amt=500,x=3)}
CAND={(k,code):cands(h,P) for k,P in CS.items() for code,h in H.items()}
def entries(cs,band_hi,dip,maxage=63):
    ev=[]
    for code,h in H.items():
        cl=CAND[(cs,code)]; n=len(h)
        for i in cl:
            R=h[i]['c']; armed=False
            for t in range(i+1,min(n-1,i+maxage)):
                y=h[t]
                if y['c']<=R*(1-dip/100): armed=True
                if t-i<2: continue
                if sum(1 for j in cl if j!=i and 2<=t-j<=maxage and h[j]['w']>h[i]['w'])>=2: continue
                if y['mc']<1000e8: continue
                if armed and R*1.01<=y['c']<=R*(1+band_hi/100): ev.append((code,t)); break
                if armed and y['c']>R*(1+band_hi/100): break
    return sorted(ev,key=lambda e:H[e[0]][e[1]]['d'])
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
ENT=[('배수3',6,3),('배수3',10,3),('배수3',3,0),('현재',6,0)]
rows=[]
for e in ENT:
    ev=entries(*e)
    for st,tp,hd in itertools.product([5,7,10,15,20,25,0],[0,10,20,30],[20,63]):
        res=[sim(c,t,st,tp,hd) for c,t in ev]
        a=[r['r'] for r in res]
        if len(a)<40: continue
        p1=[r['r'] for (c,t),r in zip(ev,res) if H[c][t]['d']>=FR]
        pa=port(ev,res,5,dt.date(2025,9,1)); pb=port(ev,res,10,dt.date(2025,9,1)); p7=port(ev,res,5,FR); p7b=port(ev,res,10,FR)
        rows.append((e,st,tp,hd,len(a),S.mean(a),sum(v>0 for v in a)/len(a)*100,min(a),sorted(a)[len(a)//10],S.mean(r['mae'] for r in res),len(p1),S.mean(p1) if p1 else 0,pa,pb,p7,p7b))
def nm(r):
    e,st,tp,hd=r[:4]; return f"{e[0]} 상단+{e[1]}% 눌림≥{e[2]}% | 손절{'-%d%%'%st if st else '없음'} 익절{'+%d%%'%tp if tp else '없음'} {hd}일"
HD="| 조합 | 신호 | 평균 | 승률 | 최악 1건 | 하위10% | 평균 최대역행 | 7~11월 평균 | 5종목 전체기간 수익/낙폭 | 10종목 전체기간 | 5종목 7~11월 | 10종목 7~11월 |\n|---|---|---|---|---|---|---|---|---|---|---|---|"
def fmt(r): return f"| {nm(r)} | {r[4]} | {r[5]:+.1f}% | {r[6]:.0f}% | {r[7]:+.0f}% | {r[8]:+.1f}% | {r[9]:+.1f}% | {r[11]:+.1f}% | {r[12][0]:+.0f}% / {r[12][1]:.0f}% | {r[13][0]:+.0f}% / {r[13][1]:.0f}% | {r[14][0]:+.0f}% / {r[14][1]:.0f}% | {r[15][0]:+.0f}% / {r[15][1]:.0f}% |"
O=[f"# 눌림목 손절 포함 시뮬레이션 (종가 진입·손절은 종가 기준·익절은 장중 터치·비용 0.25%)",f"- 데이터 끝 {LAST} · 종목 {len(H)}개 중 중간에 거래가 끊긴 종목 {len(ended)}개 · stocks 비활성 {sum(1 for v in TY.values() if not v[2])}개(생존편향 점검)","- 포트폴리오: 자금을 N등분, 빈 자리가 있을 때만 신호일 종가에 진입, 청산 시 회수, 일별 평가 낙폭", "",
"## 현재 설정 근사 (R+1~6%, 손절 -5%, 10일)"]
base=[r for r in rows if r[0]==('현재',6,0) and r[1]==5 and r[2]==0 and r[3]==20]
O+= [HD]+[fmt(r) for r in base]
O+= ["","## 전체기간 5종목 포트폴리오 수익/낙폭 비율 상위 12 (신호≥60)",HD]
def ratio(r,k): return r[k][0]/max(1,-r[k][1])
O+= [fmt(r) for r in sorted([r for r in rows if r[4]>=60],key=lambda r:-ratio(r,12))[:12]]
O+= ["","## 전체·7~11월 모두 5종목 포트 플러스 상위 12 (수익/낙폭 합)",HD]
O+= [fmt(r) for r in sorted([r for r in rows if r[4]>=60 and r[12][0]>0 and r[14][0]>0],key=lambda r:-(ratio(r,12)+ratio(r,14)))[:12]]
O+= ["","## 손절 폭별 평균(다른 변수 평균): 신호 평균수익 · 최악 1건 평균 · 5종목 포트 전체 수익/낙폭 · 7~11월","| 손절 | 평균수익 | 최악 1건 평균 | 5종목 전체 | 5종목 7~11월 |","|---|---|---|---|---|"]
for st in [5,7,10,15,20,25,0]:
    g=[r for r in rows if r[1]==st and r[4]>=60]
    O.append(f"| {'-%d%%'%st if st else '없음'} | {S.mean(r[5] for r in g):+.2f}% | {S.mean(r[7] for r in g):+.0f}% | {S.mean(r[12][0] for r in g):+.0f}% / {S.mean(r[12][1] for r in g):.0f}% | {S.mean(r[14][0] for r in g):+.0f}% / {S.mean(r[14][1] for r in g):.0f}% |")
open("pb_stop.md","w",encoding="utf-8").write("\n".join(O)); print(len(rows))
