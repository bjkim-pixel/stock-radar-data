import os, psycopg2, collections
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor()
W,BODY,POS,AMT,AX,MC,MAXAGE=0.3,10,70,500e8,4,1000e8,30
c.execute("select code,name,security_type from stocks"); NM={r[0]:r for r in c.fetchall()}
c.execute("select code,trade_date,open,high,low,close,volume,trade_amount,weight_per_share,market_cap from daily_price where trade_date>='2026-05-01' and extract(dow from trade_date) not in (0,6) order by code,trade_date")
H=collections.defaultdict(list)
for code,d,o,h,l,cl,v,a,w,mc in c.fetchall():
    if H[code] and H[code][-1]['d']==d: H[code].pop()
    H[code].append(dict(d=d,o=float(o or 0),h=float(h or 0),l=float(l or 0),c=float(cl or 0),a=float(a or 0),w=float(w or 0),mc=float(mc or 0)))
c.execute("select code,win,st,lead_nm,lead_trend from smx_state where win in ('21','63')")
SM=collections.defaultdict(dict)
for code,win,st,ln,lt in c.fetchall(): SM[code][int(win)]=(st,ln,lt)
def smfail(code):
    f=[]
    for win,nm in ((21,'1개월'),(63,'3개월')):
        r=SM[code].get(win)
        if not r: f.append(f'SM {nm} 없음'); continue
        if r[0] not in('CONT','STALL'): f.append(f'SM {nm} {r[0]}')
        elif r[2] in('DOWN','TURN'): f.append(f'SM {nm} 주도세력 {r[2]}')
    return f
rows=[]
for code,hist in H.items():
    if code not in NM: continue
    top=sorted(range(len(hist)),key=lambda i:-hist[i]['w'])[:2]
    ev=[(i,k+1) for k,i in enumerate(top) if hist[i]['d'].isoformat()>='2026-11-01']
    for i,rk in ev:
        x=hist[i]; m=len(hist); why=[]
        if NM[code][2]!='STOCK': why.append(f'종류 {NM[code][2]}')
        body=(x['c']-x['o'])/x['o']*100 if x['o']>0 else -99
        pos=(x['c']-x['l'])/(x['h']-x['l'])*100 if x['h']>x['l'] else 0
        prev=hist[max(0,i-20):i]; avg=sum(y['a'] for y in prev)/len(prev) if prev else 0
        if x['w']<W: why.append(f"무게 {x['w']:.2f}<{W}")
        if body<BODY: why.append(f'몸통 {body:.1f}%<{BODY}')
        if pos<POS: why.append(f'종가위치 {pos:.0f}%<{POS}')
        if x['a']<AMT: why.append(f"거래대금 {x['a']/1e8:.0f}억<500")
        elif avg and x['a']<AX*avg: why.append(f"거래대금 평균의 {x['a']/avg:.1f}배<4")
        if len(prev)<10: why.append('이전 일봉 부족')
        age=m-i
        if age<2: why.append(f'기준봉 후 {age}일(2일 미만)')
        if age>MAXAGE: why.append(f'{age}일 경과>{MAXAGE}')
        if hist[-1]['mc']<MC: why.append(f"시총 {hist[-1]['mc']/1e8:.0f}억<1000")
        shape_ok=not why
        # 눌림 상태(시가/종가 기준 둘 다)
        st=[]
        for refn in ('o','c'):
            ref=x[refn]; armed=False; crossed=None; mn=1e18
            for y in hist[i+1:]:
                if y['c']<=0: continue
                mn=min(mn,y['c'])
                if y['c']<ref: armed=True
                elif armed and y['c']>=ref*1.01: armed=False; crossed=y['d']
            last=hist[-1]['c']
            g=(last/ref-1)*100
            st.append(f"{'시가' if refn=='o' else '종가'}기준가 {ref:,.0f}: "+('눌림 상태' if armed else ('안 눌림(종가가 기준가 아래로 간 적 없음)' if crossed is None else f'눌림 후 {crossed} 회복')) + f" · 최종종가 {g:+.1f}%")
        sm=smfail(code)
        rows.append((x['d'],NM[code][1],rk,x['w'],age,why,st,sm))
rows.sort(key=lambda r:-r[3])
O=["# 1개월 무게 1·2위일 종목이 눌림목에서 빠지는 이유 (v4 설정 가정: 무게≥0.3·30일·시총≥1000억)","| 종목 | 순위 | 발생일 | 무게 | 경과 | 기준봉 단계 탈락 | 눌림 상태 | 스마트머니 |","|---|---|---|---|---|---|---|---|"]
for d,n,rk,w,age,why,st,sm in rows:
    O.append(f"| {n} | {rk}위 | {d.strftime('%m-%d')} | {w*100:.0f}% | {age} | {'; '.join(why) or '통과'} | {' / '.join(st)} | {'; '.join(sm) or '통과'} |")
open("pb_why.md","w",encoding="utf-8").write("\n".join(O)); print(len(rows))
