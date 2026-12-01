import os, psycopg2, collections, statistics as S, datetime as dt
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select code,name,security_type from stocks"); NM={r[0]:r for r in c.fetchall()}
c.execute("select code,trade_date,open,high,low,close,trade_amount,weight_per_share,market_cap from daily_price where extract(dow from trade_date) not in (0,6) order by code,trade_date")
H=collections.defaultdict(list)
for code,d,o,h,l,cl,a,w,mc in c.fetchall():
    if code not in NM or NM[code][2]!='STOCK': continue
    r=dict(d=d,o=float(o or 0),h=float(h or 0),l=float(l or 0),c=float(cl or 0),a=float(a or 0),w=float(w or 0),mc=float(mc or 0))
    if H[code] and H[code][-1]['d']==d: H[code].pop()
    H[code].append(r)
FR,TO=dt.date(2026,7,1),dt.date(2026,11,30); COST=0.25; MAXAGE=63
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
def signals(h,P,fr,to):
    cs=cands(h,P); n=len(h); ev=[]
    for i in cs:
        R=h[i]['c']; armed=False
        for t in range(i+1,min(n-1,i+MAXAGE)):
            y=h[t]
            if y['c']<R: armed=True
            if t-i<2: continue
            if sum(1 for j in cs if j!=i and 2<=t-j<=MAXAGE and (h[j]['w']>h[i]['w']))>=2: continue
            if y['mc']<1000e8: continue
            if armed and R*1.01<=y['c']<=R*1.06 and fr<=y['d']<=to:
                ent=y['c']; pk=max(z['c'] for z in h[t:])
                ev.append(dict(i=i,t=t,d=y['d'],ent=ent,pk=(pk/ent-1)*100,ret={k:((h[t+k]['c']/ent-1)*100-COST if t+k<n else None) for k in (5,10)}))
                break
            if y['c']>R*1.06 and armed: break
    return ev
def stat(allev,key):
    e=[x for x in allev if x['ret'][key] is not None]
    if not e: return "-"
    return f"{S.mean(x['ret'][key] for x in e):+.1f}% / 승률 {sum(x['ret'][key]>0 for x in e)/len(e)*100:.0f}%"
# 큰 상승 종목
rise=[]
for code,h in H.items():
    w=[x for x in h if FR<=x['d']<=TO]
    if len(w)<30 or w[-1]['mc']<1000e8: continue
    mn=1e18; best=0; bd=None
    for x in w:
        mn=min(mn,x['c'])
        if mn>0 and x['c']/mn-1>best: best=x['c']/mn-1; bd=x['d']
    rise.append((best*100,code,NM[code][1],bd))
rise.sort(reverse=True)
BIG=[r for r in rise if r[0]>=100]
names=['지니언스','안랩','한진칼']
for r in rise:
    if r[2] in names and r not in BIG: BIG.append(r)
CUR=dict(w=0.5,body=10,pos=70,amt=500,x=4)
O=[f"# 기준봉 기준 점검 (7~11월 큰 상승 종목 {len(BIG)}개: 기간 내 최저종가 대비 +100% 이상)","",
"## 1. 현재 기준(무게≥0.5·몸통≥10%·종가상단≥70%·500억·20일평균 4배)이 큰 상승 종목을 놓치는가","| 종목 | 최대상승 | 현재 기준 기준봉 | 현재 기준 매수신호 | 무게 1·2위 봉(기간 내) | 현재 기준 탈락 사유 |","|---|---|---|---|---|---|"]
for rs,code,nm,bd in BIG:
    h=H[code]; cs=cands(h,CUR); ev=signals(h,CUR,FR,TO)
    cb=[h[i]['d'].strftime('%m-%d') for i in cs if FR<=h[i]['d']<=TO]
    top=sorted([i for i in range(len(h)) if FR<=h[i]['d']<=TO],key=lambda i:-h[i]['w'])[:2]
    desc=[];why=[]
    for i in sorted(top):
        x=h[i]; body=(x['c']-x['o'])/x['o']*100 if x['o']>0 else 0; pos=(x['c']-x['l'])/(x['h']-x['l'])*100 if x['h']>x['l'] else 0
        prev=h[max(0,i-20):i]; mult=x['a']/(sum(y['a'] for y in prev)/len(prev)) if prev else 0
        desc.append(f"{x['d'].strftime('%m-%d')} 무게{x['w']*100:.0f}% 몸통{body:+.0f}% 위치{pos:.0f}% {x['a']/1e8:.0f}억 {mult:.1f}배")
        f=[]
        if x['w']<0.5: f.append('무게')
        if body<10: f.append('몸통')
        if pos<70: f.append('종가위치')
        if x['a']<500e8: f.append('거래대금')
        if mult<4: f.append('배수')
        why.append(','.join(f) or '통과')
    sg=f"{ev[0]['d'].strftime('%m-%d')} 진입, 이후 최고 {ev[0]['pk']:+.0f}%" if ev else "없음"
    O.append(f"| {nm} | {rs:+.0f}% | {', '.join(cb) or '없음'} | {sg} | {' / '.join(desc)} | {' / '.join(why)} |")
caught=sum(1 for _,code,_,_ in BIG if signals(H[code],CUR,FR,TO))
O.append(f"\n- 현재 기준으로 매수신호가 난 큰 상승 종목: {caught}/{len(BIG)}\n")
# 그리드
V=[("현재",CUR),("무게 0.3",{**CUR,'w':0.3}),("배수 3배",{**CUR,'x':3}),("배수 2배",{**CUR,'x':2}),("거래대금 300억",{**CUR,'amt':300}),("종가위치 50%",{**CUR,'pos':50}),("몸통 7%",{**CUR,'body':7}),
("배수3·대금300",{**CUR,'x':3,'amt':300}),("배수2·대금300·위치50",{**CUR,'x':2,'amt':300,'pos':50}),("무게0.3·배수3·대금300",{**CUR,'w':0.3,'x':3,'amt':300}),("무게만(0.5)",{'w':0.5,'body':0,'pos':0,'amt':0,'x':0}),("무게만+양봉5%",{'w':0.5,'body':5,'pos':0,'amt':0,'x':0})]
for per,(fr,to) in (("7~11월",(FR,TO)),("2025-09~2026-11(참고, 표본 확대)",(dt.date(2025,9,1),TO))):
    O+= [f"## 2. 기준봉 기준 비교 — 매수신호 {per} (A: 눌림 후 R+1%~+6%, 종가 진입)","| 기준 | 신호 | 종목 | +5일 | +10일 | 이후 최고가(평균) | 큰 상승 종목 포착 |","|---|---|---|---|---|---|---|"]
    for nm,P in V:
        ev=[];cap=0
        for code,h in H.items():
            e=signals(h,P,fr,to)
            for x in e: x['code']=code
            ev+=e
        big=len({x['code'] for x in ev}&{b[1] for b in BIG}) if per=="7~11월" else '-'
        O.append(f"| {nm} | {len(ev)} | {len({x['code'] for x in ev})} | {stat(ev,5)} | {stat(ev,10)} | {S.mean(x['pk'] for x in ev) if ev else 0:+.0f}% | {big} |")
    O.append("")
open("bar_grid.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
