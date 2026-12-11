# -*- coding: utf-8 -*-
"""읽기 전용: C 보유일×국면, A 변형(기울기·빠른 청산·추가매수 없음 확인). 결과: 409.md"""
import os,numpy as np,pandas as pd,psycopg2
c=psycopg2.connect(os.environ["SUPABASE_DB_URL"]);c.set_session(readonly=True,autocommit=True);Q=lambda s:pd.read_sql(s,c)
out=[];p=lambda s="":out.append(str(s))
E=Q("select code,trade_date d,open,high,low,close from etf_daily where code in ('069500','114800','122630','252670') and close>0 order by 2")
E["d"]=pd.to_datetime(E.d);E[["open","high","low","close"]]=E[["open","high","low","close"]].astype(float)
W={k:g.set_index("d")[["open","high","low","close"]] for k,g in E.groupby("code")}
k=W["069500"].copy();k["pc"]=k.close.shift(1);k["chg"]=k.close/k.pc*100-100
for n in (5,20,60,120):k[f"m{n}"]=k.close.rolling(n).mean()
k["s60"]=k.m60-k.m60.shift(5)
ev=Q("select event_date d,title from market_events where kind='sidecar'");ev.d=pd.to_datetime(ev.d)
sell=set(ev[ev.title.str.contains("매도")&~ev.title.str.contains("코스닥")].d)
COST=0.1
def st(rs,nm):
    rs=np.array(rs,float)
    return f"| {nm} | {len(rs)} | {np.mean(rs>0)*100:.0f}% | {rs.mean():+.2f}% | {np.median(rs):+.2f}% | {rs.min():+.1f}% |" if len(rs) else f"| {nm} | 0 |||||"
H="| 구분 | 건수 | 승률 | 평균 | 중앙 | 최악 |\n|---|---:|---:|---:|---:|---:|"
L=W["122630"];li=list(L.index)
p("## C 보유일 × 국면(122630, 15:10 매수 · N거래일째 종가)\n"+H)
for reg in ("아래","위","전체"):
    for h in (1,2,3,5):
        rs=[]
        for d in k.index:
            r=k.loc[d]
            if d not in L.index or np.isnan(r.m60) or not((d in sell) or r.chg<=-4):continue
            if reg=="아래" and not r.close<r.m60:continue
            if reg=="위" and not r.close>=r.m60:continue
            i=li.index(d)
            if i+h>=len(li):continue
            rs.append((L.close[li[i+h]]/L.close[d]-1)*100-COST)
        p(st(rs,f"60일선 {reg} · {h}일"))
# 같은 신호가 연속으로 나는 날(추가 신호) — 겹치는 건수
dd=[d for d in k.index if ((d in sell) or k.chg[d]<=-4)]
p(f"\n- C 신호일 {len(dd)}일 중 앞 신호 2거래일 안에 또 난 날: {sum(1 for a,b in zip(dd,dd[1:]) if (k.index.get_loc(b)-k.index.get_loc(a))<=2)}일")
# A 변형
inv=W["114800"]
def runA(on,exit_on=None,entry="close"):
    idx=[d for d in k.index if d in inv.index];rs=[];pos=None;days=0;held=0
    for i,d in enumerate(idx[:-1]):
        nx=idx[i+1]
        if pos is None and on(d):pos=inv.close[d] if entry=="close" else inv.open[nx];held=0
        elif pos is not None:
            held+=1
            if (exit_on(d) if exit_on else not on(d)):rs.append((inv.close[d]/pos-1)*100-COST);days+=held;pos=None
    return rs,days
def onA(d,**kw):
    r=k.loc[d]
    if np.isnan(r.m60):return False
    return r.close<r.m60
p("\n## A 변형(114800) — 진입 조건·청산 조건\n"+H.replace("최악","최악")+"")
V=[("현재: 종가<60일선 진입·60일선 회복 청산",lambda d:onA(d),None),
   ("+ 60일선 하락 중(5일 기울기<0)",lambda d:onA(d) and k.s60[d]<0,None),
   ("+ 20일선<60일선(역배열)",lambda d:onA(d) and k.m20[d]<k.m60[d],None),
   ("60일선 아래 진입 · 20일선 회복 시 청산(빠른 청산)",lambda d:onA(d),lambda d:k.close[d]>k.m20[d]),
   ("60일선 아래 진입 · 5일선 회복 시 청산",lambda d:onA(d),lambda d:k.close[d]>k.m5[d]),
   ("역배열+기울기 · 20일선 회복 청산",lambda d:onA(d) and k.s60[d]<0 and k.m20[d]<k.m60[d],lambda d:k.close[d]>k.m20[d])]
for nm,on,ex in V:
    rs,dy=runA(on,ex);p(st(rs,nm)+f" 보유 {dy}일")
# 069500 국면별 기간 요약
reg=k.dropna(subset=["m60"]);on=reg.close<reg.m60
p(f"\n- 60일선 아래였던 날 {int(on.sum())}/{len(reg)}일 · 그 기간 KODEX 200 일평균 {reg.chg[on].mean():+.2f}% (위: {reg.chg[~on].mean():+.2f}%)")
p(f"- 오늘 KODEX 200 {k.close.iloc[-1]:,.0f} · 60일선 {k.m60.iloc[-1]:,.0f} ({(k.close.iloc[-1]/k.m60.iloc[-1]-1)*100:+.1f}%) · 20일선 {k.m20.iloc[-1]:,.0f} · 60일선 5일 기울기 {k.s60.iloc[-1]:+.0f}")
# B 요일·갭
try:
    s=Q("select trade_date d,foreign_net s from market_investor_detail where market='KOSPI'");f=Q("select trade_date d,foreign_net f from market_investor_daily where market='FUT'")
    s.d=pd.to_datetime(s.d);f.d=pd.to_datetime(f.d);sf=s.merge(f,on="d");sf=sf[(sf.s<0)&(sf.f<0)]
    b=W["252670"];bi=list(b.index);g1=[];g2=[];big=[];sm=[]
    for _,r in sf.iterrows():
        d=r.d
        if d not in bi or bi.index(d)+1>=len(bi):continue
        n=bi[bi.index(d)+1];o,h,l,cl=b.loc[n];gap=(o/b.close[d]-1)*100;v=(cl/o-1)*100-COST
        (g1 if gap>=1 else g2).append(v);(big if (r.s+r.f)<=-10000 else sm).append(v)
    p("\n## B 세부(252670 시가→종가)\n"+H);p(st(g1,"시가가 전날보다 1%↑ 높게 시작(이미 반영)"));p(st(g2,"시가 갭 1% 미만"))
    p(st(big,"현물+선물 순매도 합 1조↑"));p(st(sm,"1조 미만"))
except Exception as e:p(f"B 오류 {e}")
open("409.md","w",encoding="utf-8").write("\n".join(out))
