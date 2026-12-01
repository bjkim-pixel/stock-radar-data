import os, psycopg2, json, collections, statistics as S, datetime as dt
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]).cursor(); O=["# 주도 업종·테마 동반 상승 검증 (A·C 후보/매수 기록)"]
c.execute("select source,count(*),min(trade_date),max(trade_date) from intraday_candidates group by 1 order by 2 desc"); O.append("후보 기록 출처: "+str(c.fetchall()))
c.execute("select snapshot from intraday_candidates limit 1"); O.append("snapshot 예: "+json.dumps(c.fetchone()[0],ensure_ascii=False)[:500])
c.execute("select payload from my_themes where id='all'"); TH=c.fetchone()[0].get('themes',[])
c.execute("select code,trade_date,open,close,change_pct from daily_price where trade_date>='2026-10-20' and extract(dow from trade_date) not in (0,6)")
PX={}; DATES=set()
for code,d,o,cl,ch in c.fetchall(): PX[(code,d)]=(float(o or 0),float(cl or 0),float(ch or 0)); DATES.add(d)
DL=sorted(DATES); NXT={d:DL[i+1] for i,d in enumerate(DL[:-1])}; PRV={DL[i+1]:d for i,d in enumerate(DL[:-1])}
c.execute("select code,trade_date,sector from v_screener where trade_date>='2026-10-20'"); SEC={(a,b):s for a,b,s in c.fetchall()}
c.execute("select trade_date,sector,avg_change_pct,rs5_rank,rs_rank,stock_count from sector_daily where market='ALL' and trade_date>='2026-10-20'"); SD={(d,s):(float(a or 0),r5,r,n) for d,s,a,r5,r,n in c.fetchall()}
c.execute("select trade_date,code,source,rank,snapshot from intraday_candidates where trade_date>='2026-10-20' order by trade_date")
rows=[]
for d,code,src,rk,sn in c.fetchall():
    sn=sn or {}
    pr=None
    for k in ('price','pickPx','selPx','px','p'):
        if isinstance(sn,dict) and sn.get(k): pr=float(sn[k]); break
    if not pr and (code,d) in PX: pr=PX[(code,d)][0]
    if not pr or (code,d) not in PX: continue
    cl=PX[(code,d)][1]; r0=(cl/pr-1)*100
    nd=NXT.get(d); r1=(PX[(code,nd)][1]/pr-1)*100 if nd and (code,nd) in PX else None
    sec=SEC.get((code,d)); sd=SD.get((d,sec)); sdp=SD.get((PRV.get(d),sec)) if PRV.get(d) else None
    # 테마 동반상승: 내 테마 중 이 종목이 속한 테마에서, 다른 종목 중 당일 +3% 이상 개수
    tm=[t for t in TH if code in t.get('codes',[])]; peers=0; tb=0
    for t in tm:
        oth=[x for x in t['codes'] if x!=code and (x,d) in PX]
        up=[x for x in oth if PX[(x,d)][2]>=3]; peers=max(peers,len(up)); tb=max(tb,len(up)/len(oth) if oth else 0)
    rows.append(dict(d=d,code=code,src=src,r0=r0,r1=r1,secchg=sd[0] if sd else None,prev_rank5=sdp[1] if sdp else None,intheme=bool(tm),peers=peers,tb=tb,secN=sd[3] if sd else None))
O.append(f"분석 대상 후보 {len(rows)}건, 일자 {len({r['d'] for r in rows})}일")
def grp(nm,f,rs):
    g=collections.defaultdict(list)
    for r in rs:
        k=f(r)
        if k is not None: g[k].append(r)
    for k in sorted(g,key=str):
        v=g[k]; a=[x['r0'] for x in v]; b=[x['r1'] for x in v if x['r1'] is not None]
        O.append(f"| {nm} | {k} | {len(v)} | {S.mean(a):+.2f}% | {sum(x>0 for x in a)/len(a)*100:.0f}% | {(S.mean(b) if b else 0):+.2f}% |")
srcs=[s for s,_ in sorted(collections.Counter(r['src'] for r in rows).items(),key=lambda x:-x[1])][:4]
for scope,rs in [("전체",rows)]+[(f"출처 {s}",[r for r in rows if r['src']==s]) for s in srcs]:
    if len(rs)<30: continue
    O+= ["",f"## {scope} ({len(rs)}건)","| 구분 | 값 | 건수 | 당일 종가수익(선정가→종가) | 승률 | 다음날 종가수익 |","|---|---|---|---|---|---|"]
    qs=sorted(x['secchg'] for x in rs if x['secchg'] is not None)
    if qs:
        q1,q2=qs[len(qs)//3],qs[2*len(qs)//3]
        grp('당일 업종 평균상승률(마감 후 알 수 있는 값)',lambda r:None if r['secchg'] is None else ('상위1/3' if r['secchg']>=q2 else '중간' if r['secchg']>=q1 else '하위1/3'),rs)
    grp('전일 업종 5일 강도 순위(장중 사용 가능)',lambda r:None if r['prev_rank5'] is None else ('1~5위' if r['prev_rank5']<=5 else '6~15위' if r['prev_rank5']<=15 else '16위 이하'),rs)
    grp('내 테마 소속 + 같은 테마 다른 종목 +3%↑',lambda r:('테마 밖' if not r['intheme'] else '테마 안·동반 0' if r['peers']==0 else '테마 안·동반 1' if r['peers']==1 else '테마 안·동반 2+'),rs)
open("theme_bt.md","w",encoding="utf-8").write("\n".join(O)); print("ok")
