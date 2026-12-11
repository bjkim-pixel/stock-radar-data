# -*- coding: utf-8 -*-
"""읽기 전용: 인버스 A·B·C 점검 — 오늘 동작 + 매수 시점별 과거 성과 비교. 결과: 408.md"""
import os, json, numpy as np, pandas as pd, psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.set_session(readonly=True,autocommit=True)
Q=lambda s: pd.read_sql(s,c)
out=[];p=lambda s="":out.append(str(s))
def T(t,s):
    try: df=Q(s); p(f"\n## {t}"); p(df.to_markdown(index=False) if len(df) else "(없음)")
    except Exception as e: p(f"\n## {t}\n오류 {e}")
IDS="('inverse-regime','inverse-flow','sidecar-rebound')"
T("전략 설정","select id,enabled,archived,left(params::text,400) params from auto_strategies where id in "+IDS)
T("오늘 판정(auto_diag)","select strategy_id,code,stage,left(fails::text,200) fails,best_at from auto_diag where trade_date=current_date and strategy_id in "+IDS)
T("가상 체결(11/26~)","select ts,code,side,qty,price,left(coalesce(sid,''),30) sid from paper_fills where code in ('114800','252670','122630','069500') and ts>='2026-11-26' order by ts")
T("가상 보유","select * from paper_positions where code in ('114800','252670','122630')")
T("사이드카 기록(60일)","select event_date,title from market_events where kind='sidecar' and event_date>=current_date-60 order by 1 desc")
T("최근 10일 ETF 일봉","select trade_date,code,open,high,low,close from etf_daily where code in ('069500','114800','252670','122630') and trade_date>=current_date-14 order by 1 desc,2")
# ── 과거 검증
E=Q("select code,trade_date d,open,high,low,close from etf_daily where code in ('069500','114800','252670','122630') and close>0 order by 2")
E["d"]=pd.to_datetime(E.d);E[["open","high","low","close"]]=E[["open","high","low","close"]].astype(float)
W={k:g.set_index("d")[["open","high","low","close"]] for k,g in E.groupby("code")}
k=W["069500"].copy();k["ma60"]=k.close.rolling(60).mean();k["pc"]=k.close.shift(1);k["chg"]=k.close/k.pc*100-100;k["lowchg"]=k.low/k.pc*100-100
p(f"\n## 자료 범위\n- 069500 {k.index.min().date()}~{k.index.max().date()} {len(k)}일; " + ", ".join(f"{c} {W[c].index.min().date()}~ {len(W[c])}일" for c in ['114800','252670','122630']))
COST=0.1
def stats(rs,name):
    rs=np.array(rs,float)
    if not len(rs): return f"| {name} | 0 | – | – | – | – |"
    return f"| {name} | {len(rs)} | {np.mean(rs>0)*100:.0f}% | {rs.mean():+.2f}% | {np.median(rs):+.2f}% | {(np.prod(1+rs/100)-1)*100:+.1f}% |"
H="| 방식 | 건수 | 승률 | 평균 | 중앙 | 누적 |\n|---|---:|---:|---:|---:|---:|"
# A: 하락 국면(종가<60일선) 보유. 진입·청산 시점 비교
inv=W["114800"];dd=k.dropna(subset=["ma60"]).index.intersection(inv.index)
def runA(entry,exitw,ma=60,conf=1):
    kk=k.copy();kk["m"]=kk.close.rolling(ma).mean();on=(kk.close<kk.m)
    if conf>1: on=on.rolling(conf).sum()==conf
    idx=[d for d in kk.index if d in inv.index and not np.isnan(kk.m.get(d,np.nan))];rs=[];pos=None
    for i,d in enumerate(idx[:-1]):
        nx=idx[i+1]
        if pos is None and on[d]:
            pos=inv.close[d] if entry=="close" else inv.open[nx]
        elif pos is not None and not on[d]:
            px=inv.close[d] if exitw=="close" else inv.open[nx];rs.append((px/pos-1)*100-COST);pos=None
    return rs
p("\n## A 하락 국면 보유(114800) — 매수·청산 시점별\n"+H)
for nm,a in [("현재: 신호일 15:10(≈종가) 매수 · 종가 청산","close|close"),("다음날 시가 매수 · 종가 청산","open|close"),("15:10 매수 · 다음날 시가 청산","close|open"),("다음날 시가 매수 · 다음날 시가 청산","open|open")]:
    e,x=a.split("|");p(stats(runA(e,x),nm))
for ma,cf in [(60,2),(20,1),(120,1)]:
    p(stats(runA("close","close",ma,cf),f"변형: {ma}일선{' · 2일 연속 확인' if cf>1 else ''}"))
# B: 외국인 현물·선물 동반 순매도 다음날
try:
    s=Q("select trade_date d,foreign_net s from market_investor_detail where market='KOSPI' order by 1");f=Q("select trade_date d,foreign_net f from market_investor_daily where market='FUT' order by 1")
    s.d=pd.to_datetime(s.d);f.d=pd.to_datetime(f.d);sf=s.merge(f,on="d");sf=sf[(sf.s<0)&(sf.f<0)]
    b=W["252670"];bi=list(b.index);rsOC=[];rsCC=[];rsLate=[];rsStop=[]
    for d in sf.d:
        if d not in bi: continue
        i=bi.index(d)
        if i+1>=len(bi): continue
        n=bi[i+1];o,h,l,cl=b.loc[n];pc=b.close[d]
        rsOC.append((cl/o-1)*100-COST);rsCC.append((cl/pc-1)*100-COST)
        rsStop.append(((o*0.96)/o-1)*100-COST if l<=o*0.96 else (cl/o-1)*100-COST)
    p(f"\n## B 외국인 동반 순매도 다음날(252670 2X) — 신호 {len(sf)}일(자료 {s.d.min().date()}~)\n"+H)
    p(stats(rsOC,"현재: 시가(09:10) 매수 · 종가(15:15) 청산"));p(stats(rsStop,"같음 + 손절 −4%(장중 저가 기준)"))
    p(stats(rsCC,"참고: 전날 종가에 샀다면(신호가 장후라 실제로는 불가)"))
except Exception as e: p(f"\n## B 오류 {e}")
# C: 큰 하락일 반등(레버리지 122630)
L=W["122630"];li=list(L.index)
ev=Q("select event_date d,title from market_events where kind='sidecar'");ev.d=pd.to_datetime(ev.d)
sell=set(ev[ev.title.str.contains("매도")&~ev.title.str.contains("코스닥")].d)
def runC(trig,entry,hold):
    rs=[]
    for d in k.index:
        if d not in L.index: continue
        r=k.loc[d]
        hit=(d in sell) or (r.chg<=-4) if trig=="close" else ((d in sell) or (r.lowchg<=-4))
        if not hit: continue
        i=li.index(d)
        if i+hold>=len(li): continue
        if entry=="close": px=L.close[d]
        elif entry=="open1": px=L.open[li[i+1]]
        elif entry=="trig":   # 장중 −4% 닿는 순간 지수 −4% 가격(레버리지는 약 −8%)에 지정가 체결 가정
            px=L.close[li[i-1]]*0.92 if L.low[d]<=L.close[li[i-1]]*0.92 else L.close[d]
        ex=L.close[li[i+hold]] if entry!="open1" else L.close[li[i+hold]]
        rs.append((ex/px-1)*100-COST)
    return rs
p("\n## C 매도 사이드카/−4% 하락일 반등(122630 레버리지) — 매수 시점·보유일별\n"+H)
for nm,a in [("현재: 종가 −4%↓ 또는 사이드카 · 15:10 매수 · 이틀째 종가","close|close|2"),("같은 신호 · 다음날 종가 청산(1일)","close|close|1"),("같은 신호 · 다음날 시가 매수 · 이틀째 종가","close|open1|2"),
             ("장중 저가 −4%↓(장중 신호) · 15:10 매수 · 이틀째","intra|close|2"),("장중 −4% 닿는 순간 매수(지정가 근사) · 이틀째","intra|trig|2"),("장중 −4% 순간 매수 · 다음날 종가","intra|trig|1")]:
    t,e,h=a.split("|");p(stats(runC(t,e,int(h)),nm))
# C를 하락 국면 여부로 나눔
rr=[];rf=[]
for d in k.index:
    if d not in L.index: continue
    r=k.loc[d]
    if not((d in sell) or r.chg<=-4) or np.isnan(r.ma60): continue
    i=li.index(d)
    if i+2>=len(li): continue
    v=(L.close[li[i+2]]/L.close[d]-1)*100-COST;(rr if r.close<r.ma60 else rf).append(v)
p("\n### C — 하락 국면(60일선 아래) 여부\n"+H);p(stats(rr,"60일선 아래(하락 국면)"));p(stats(rf,"60일선 위"))
open("408.md","w",encoding="utf-8").write("\n".join(out))
