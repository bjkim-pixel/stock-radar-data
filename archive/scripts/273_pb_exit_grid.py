import os, psycopg2, collections, statistics as S, datetime as dt, itertools
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select code,security_type from stocks"); TY=dict(c.fetchall())
c.execute("select code,trade_date,open,high,low,close,trade_amount,weight_per_share,market_cap from daily_price where extract(dow from trade_date) not in (0,6) order by code,trade_date")
H=collections.defaultdict(list)
for code,d,o,h,l,cl,a,w,mc in c.fetchall():
    if TY.get(code)!='STOCK': continue
    r=dict(d=d,o=float(o or 0),h=float(h or 0),l=float(l or 0),c=float(cl or 0),a=float(a or 0),w=float(w or 0),mc=float(mc or 0))
    if H[code] and H[code][-1]['d']==d: H[code].pop()
    H[code].append(r)
LAST=max(h[-1]['d'] for h in H.values()); FR=dt.date(2026,7,1); COST=0.25
CS={'현재':dict(w=0.5,body=10,pos=70,amt=500,x=4),'배수3':dict(w=0.5,body=10,pos=70,amt=500,x=3)}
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
CAND={(k,code):cands(h,P) for k,P in CS.items() for code,h in H.items()}
def entries(cs,band_hi,dip,maxage):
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
                if armed and R*1.01<=y['c']<=R*(1+band_hi/100): ev.append((code,t,i)); break
                if armed and y['c']>R*(1+band_hi/100): break
    return ev
def sim(code,t,stop,tp,trail,hold):
    h=H[code]; ent=h[t]['c']; peak=ent; n=len(h)
    for j in range(1,hold+1):
        if t+j>=n: y=h[n-1]; return (y['c']/ent-1)*100-COST,j-1
        y=h[t+j]
        if tp and y['h']>=ent*(1+tp/100): return max(tp,(y['o']/ent-1)*100 if y['o']>=ent*(1+tp/100) else tp)-COST,j
        if stop and y['c']<=ent*(1-stop/100): return (y['c']/ent-1)*100-COST,j
        peak=max(peak,y['c'])
        if trail and y['c']<=peak*(1-trail/100): return (y['c']/ent-1)*100-COST,j
    y=h[t+hold]; return (y['c']/ent-1)*100-COST,hold
STOP=[3,5,7,10,0]; TP=[0,10,15,20,30,50]; TR=[0,8,12,18]; HOLD=[10,20,40,63]
ENT=[(cs,b,d,a) for cs in CS for b in (3,6,10) for d in (0,3,6) for a in (30,63)]
rows=[]; E={}
for e in ENT: E[e]=entries(*e)
for e,ev in E.items():
    for st,tp,tr,hd in itertools.product(STOP,TP,TR,HOLD):
        if st==0 and tr==0 and tp==0 and hd==63: pass
        r=[(sim(code,t,st,tp,tr,hd),H[code][t]['d']) for code,t,i in ev]
        if len(r)<30: continue
        a=[x[0][0] for x in r]; p1=[x[0][0] for x in r if x[1]>=FR]
        rows.append((e,st,tp,tr,hd,len(a),S.mean(a),sum(v>0 for v in a)/len(a)*100,S.mean(x[0][1] for x in r),len(p1),S.mean(p1) if p1 else None,sum(v for v in a if v>0)/max(1e-9,-sum(v for v in a if v<0))))
def fmt(r): e,st,tp,tr,hd,n,m,w,ah,n1,m1,pf=r; return f"| {e[0]} 상단+{e[1]}% 눌림≥{e[2]}% {e[3]}일 | 손절{'-%d%%'%st if st else '없음'} 익절{'+%d%%'%tp if tp else '없음'} 추적{'-%d%%'%tr if tr else '없음'} 최대{hd}일 | {n} | {m:+.2f}% | {w:.0f}% | {pf:.2f} | {ah:.1f} | {n1} | {('%+.2f%%'%m1) if m1 is not None else '-'} |"
HD="| 진입 | 청산 | 신호 | 평균 | 승률 | 손익비(PF) | 평균보유 | 7~11월 신호 | 7~11월 평균 |\n|---|---|---|---|---|---|---|---|---|"
O=[f"# 눌림목 매수 후 구간 최적화 (A: 기준봉 종가 R, 눌림 후 R+1%~상단 진입, 종가 진입, 비용 0.25%, 기간 2025-09~2026-11 전체 / 7~11월 별도 표시, 손절은 종가 기준·익절은 장중 터치, 데이터 끝 {LAST})",f"- 조합 {len(rows)}개 · 신호 30건 이상만 · 겹치는 보유 무시(신호별 독립)","",
"## 기준(현재 설정 근사): 상단+6% 눌림≥0% 63일, 손절 -5%, 익절·추적 없음, 최대 10일",HD]
base=[r for r in rows if r[0]==('현재',6,0,63) and r[1]==5 and r[2]==0 and r[3]==0 and r[4]==10]
O+= [fmt(r) for r in base]
O+= ["","## 전체 기간 평균 수익 상위 15 (신호 ≥80건)",HD]
top=sorted([r for r in rows if r[5]>=80],key=lambda r:-r[6])[:15]; O+= [fmt(r) for r in top]
O+= ["","## 전체 기간·7~11월 모두 플러스 중 평균 상위 12 (신호 ≥80, 7~11월 ≥15건)",HD]
both=sorted([r for r in rows if r[5]>=80 and r[9]>=15 and r[10] is not None and r[10]>0 and r[6]>0],key=lambda r:-(r[6]+r[10]))[:12]; O+= [fmt(r) for r in both] or ["(없음)"]
O+= ["","## 7~11월 평균 상위 10 (7~11월 ≥20건)",HD]
t1=sorted([r for r in rows if r[9]>=20 and r[10] is not None],key=lambda r:-r[10])[:10]; O+= [fmt(r) for r in t1]
# 한계 효과
O+= ["","## 변수별 평균 효과(다른 변수 평균, 전체 기간 평균수익 / 7~11월 평균)","| 변수 | 값 | 전체 | 7~11월 |","|---|---|---|---|"]
def eff(name,idx,fn=lambda v:v):
    g=collections.defaultdict(list); g1=collections.defaultdict(list)
    for r in rows:
        k=fn(r) if callable(fn) else r[idx]; g[k].append(r[6]); 
        if r[10] is not None: g1[k].append(r[10])
    for k in sorted(g,key=str): O.append(f"| {name} | {k} | {S.mean(g[k]):+.2f}% | {S.mean(g1[k]) if g1[k] else 0:+.2f}% |")
eff('손절%',1,lambda r:r[1]); eff('익절%',2,lambda r:r[2]); eff('추적%',3,lambda r:r[3]); eff('최대보유일',4,lambda r:r[4])
eff('진입 상단%',0,lambda r:r[0][1]); eff('눌림 깊이%',0,lambda r:r[0][2]); eff('관찰일',0,lambda r:r[0][3]); eff('기준봉 세트',0,lambda r:r[0][0])
open("pb_exit.md","w",encoding="utf-8").write("\n".join(O)); print(len(rows))
