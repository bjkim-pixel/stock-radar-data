import os, psycopg2, collections, statistics as S
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
c.execute("select code,security_type from stocks"); TY=dict(c.fetchall())
c.execute("select min(trade_date),max(trade_date) from daily_price"); rng=c.fetchone()
c.execute("select code,trade_date,open,high,low,close,trade_amount,weight_per_share,market_cap from daily_price where extract(dow from trade_date) not in (0,6) order by code,trade_date")
H=collections.defaultdict(list)
for code,d,o,h,l,cl,a,w,mc in c.fetchall():
    if TY.get(code)!='STOCK': continue
    r=dict(d=d,o=float(o or 0),h=float(h or 0),l=float(l or 0),c=float(cl or 0),a=float(a or 0),w=float(w or 0),mc=float(mc or 0))
    if H[code] and H[code][-1]['d']==d: H[code].pop()
    H[code].append(r)
COST=0.25; HOR=(1,3,5,10); MAXAGE=63
def run(WMIN):
    ev={'A':[],'B':[]}; pair=[]
    for code,h in H.items():
        n=len(h)
        if n<40: continue
        cand=[]
        for i in range(10,n):
            x=h[i]
            if not(x['o']>0 and x['c']>x['o'] and x['h']>x['l'] and x['w']>=WMIN and x['a']>=500e8): continue
            if (x['c']-x['o'])/x['o']*100<10 or (x['c']-x['l'])/(x['h']-x['l'])*100<70: continue
            prev=h[max(0,i-20):i]; avg=sum(y['a'] for y in prev)/len(prev)
            if x['a']<4*avg: continue
            cand.append(i)
        for i in cand:
            R=h[i]['c']; first={}
            armed=False
            for t in range(i+1,min(n-1,i+MAXAGE)):
                y=h[t]
                if t-i<2: 
                    if y['c']<R: armed=True
                    continue
                # 같은 시점 top-2 무게 순위
                rk=sum(1 for j in cand if j!=i and 2<=t-j<=MAXAGE and h[j]['w']>h[i]['w'])
                if rk>=2: 
                    if y['c']<R: armed=True
                    continue
                if y['mc']<1000e8: 
                    if y['c']<R: armed=True
                    continue
                ma=sum(z['c'] for z in h[t-20:t])/20
                if armed and 'A' not in first and R*1.01<=y['c']<=R*1.06: first['A']=t
                if armed and 'B' not in first and y['c']>=ma and y['c']<=ma*1.06 and h[t-1]['c']<h[t-1]['c']*10: first['B']=t
                if armed and y['c']>=R*1.01 and 'A' not in first: break  # R 회복(상단 초과) → 무장 해제
                if y['c']<R: armed=True
                if 'A' in first and 'B' in first: break
            for k,t in first.items():
                ent=h[t]['c']
                if t+10>=n: continue
                rets={d:(h[t+d]['c']/ent-1)*100-COST for d in HOR}
                mx=max(h[t+j]['h'] for j in range(1,11))/ent*100-100
                ex=None
                for j in range(1,11):
                    if h[t+j]['c']<=ent*0.95: ex=(h[t+j]['c']/ent-1)*100-COST; break
                if ex is None: ex=rets[10]
                ev[k].append(dict(code=code,t=h[t]['d'],i=i,rets=rets,mx=mx,ex=ex,gapR=(ent/R-1)*100,tdx=t))
            if 'A' in first and 'B' in first: pair.append((first['A'],first['B']))
    return ev,pair
O=[f"# 눌림목 매수시점 비교: R+1%~+6% 돌파(A) vs 20일 평균가 돌파(B)", f"- 데이터 {rng[0]}~{rng[1]} · 신호=종가 기준(15:10 근사) · 진입=신호일 종가 · 왕복비용 {COST}% · 스마트머니 조건 미적용(과거 자료 없음) · 20일 평균 = 신호일 직전 20거래일 종가 평균", "- 눌림 인정=기준봉 후 종가가 R 아래 마감한 적 있음. A: 종가가 R×1.01~R×1.06. B: 종가가 20일평균 이상~+6% 이내(첫 날). 기준봉=양봉+10%·종가상단70%·500억·20일평균 4배·시총1000억, 무게 1·2위·63일 이내", ""]
for W in (0.3,0.5):
    ev,pair=run(W)
    O.append(f"## 기준봉 무게 하한 {W}")
    O.append("| 방식 | 신호수 | 종목수 | +1일 | +3일 | +5일 | +10일 | +10일 승률 | 10일내 최고(평균) | 손절−5% 반영 평균 | 중앙값(+10일) |"); O.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for k,nm in (('A','A R+1%돌파'),('B','B 20일평균 돌파')):
        e=ev[k]
        if not e: O.append(f"| {nm} | 0 |"); continue
        f=lambda d: f"{S.mean(x['rets'][d] for x in e):+.2f}%"
        O.append(f"| {nm} | {len(e)} | {len({x['code'] for x in e})} | {f(1)} | {f(3)} | {f(5)} | {f(10)} | {sum(x['rets'][10]>0 for x in e)/len(e)*100:.0f}% | {S.mean(x['mx'] for x in e):+.1f}% | {S.mean(x['ex'] for x in e):+.2f}% | {S.median(x['rets'][10] for x in e):+.2f}% |")
    # 같은 기준봉에서 둘 다 나온 경우
    a={(x['code'],x['i']):x for x in ev['A']}; b={(x['code'],x['i']):x for x in ev['B']}
    both=[k for k in a if k in b]
    if both:
        O.append(f"- 같은 기준봉에서 A·B 둘 다 발생 {len(both)}건: A가 먼저 {sum(a[k]['tdx']<b[k]['tdx'] for k in both)} · 같은 날 {sum(a[k]['tdx']==b[k]['tdx'] for k in both)} · B가 먼저 {sum(a[k]['tdx']>b[k]['tdx'] for k in both)}; 그 건들의 +10일 평균 A {S.mean(a[k]['rets'][10] for k in both):+.2f}% / B {S.mean(b[k]['rets'][10] for k in both):+.2f}%")
    ex=[k for k in ev['B'] if k['gapR']<0]
    O.append(f"- B 신호 중 기준가 R 아래(눌림 중) 진입 {len(ex)}건({len(ex)/max(1,len(ev['B']))*100:.0f}%) · +10일 평균 {S.mean(x['rets'][10] for x in ex) if ex else 0:+.2f}%")
    O.append("")
open("pb_ma20.md","w",encoding="utf-8").write("\n".join(O)); print("\n".join(O))
