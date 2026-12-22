'use strict';
/* 전략 "주도주 상황판"(2026-12-22, 사용자 승인) — 화면(web/index.html)의 LB-CALC 구간과 글자까지 같은 계산을 쓴다(test/lead-board.test.js 가 확인).
   화면 쪽을 고치면 이 파일도 같이 고칠 것. 매도는 당일 주도주(wl.js exitCheck)와 같은 틀: 10일선 이탈 · -8% · 20거래일 */
/*LB-CALC:시작 — 순수 계산(화면 요소 없음). relay-server/test/lead-board.test.js 가 이 구간을 그대로 꺼내 시험함
  규칙(2026-12-22 검증): 묶음 = 내 테마(5종목 이상) 우선, 나머지는 기존 업종(5종목 이상). 시장 = 추적 종목 평균 지수가 20일선 위.
  묶음의 20일 시장 대비 1~3위 → 그 안에서 종목 20일 시장 대비 1~3위 → 20일 평균 거래대금 100억↑ → 묶음당 2종목, 모두 5종목 */
const LB={W:20,TOP:3,K:3,AMT:100,PER:2,N:5,MIN:5,CHG:28,STOP:8};
function lbCalc(B,quotes,themes,qday){
  const codes=Object.keys(B.st),T0=B.days.length,live=!!(quotes&&quotes.size&&qday>B.d),T=T0+(live?1:0),J=codes.length;
  const X=codes.map(c=>{const s=B.st[c],q=live?quotes.get(c):null,p=s[2].slice();if(live)p.push(q&&q.p>0?q.p:null);
    const r=new Array(T).fill(null);for(let t=1;t<T;t++)if(p[t]!=null&&p[t-1]!=null){const v=p[t]/p[t-1]-1;r[t]=Math.abs(v)>.31?null:v;}
    if(live)r[T-1]=q&&q.p>0&&Math.abs(q.c)<=31?q.c/100:null;
    return {c,n:s[0],sec:s[1],p,r,a20:s[3],sh:s[4],f5:s[5],i5:s[6],f20:s[7],i20:s[8],cap:s[9],q,am:live?(q&&q.a||0):s[10]==null?null:s[10]*1e8};});
  // 묶음 나누기
  const G=new Map(),of={},small=[];
  for(const t of themes||[]){const m=[...new Set(t.codes||[])].filter(c=>B.st[c]&&!of[c]);if(m.length<LB.MIN){if(m.length)small.push({name:t.name,m});continue;}
    m.forEach(c=>of[c]="T:"+t.name);G.set("T:"+t.name,{id:"T:"+t.name,name:t.name,mine:true,m});}
  const S={};X.forEach(x=>{if(!of[x.c]&&x.sec&&x.sec!=="-")(S[x.sec]=S[x.sec]||[]).push(x.c);});
  for(const k in S)if(S[k].length>=LB.MIN){S[k].forEach(c=>of[c]="S:"+k);G.set("S:"+k,{id:"S:"+k,name:k,mine:false,m:S[k]});}
  const mean=(A,t)=>{let a=0,n=0;for(const x of A)if(x.r[t]!=null){a+=x.r[t];n++;}return n?a/n:0;};
  const by=new Map(X.map(x=>[x.c,x])),cumOf=A=>{const z=[0];for(let t=1;t<T;t++)z[t]=z[t-1]+Math.log1p(mean(A,t));return z;};
  const mc=cumOf(X),ex=(z,t,w)=>t-w<0?null:(Math.exp(z[t]-z[t-w])-Math.exp(mc[t]-mc[t-w]))*100;
  // 시장: 평균 지수와 20일선
  const M=mc.map(Math.exp),ma=t=>{let a=0;for(let i=t-19;i<=t;i++)a+=M[i];return a/20;},L=T-1;
  const mkt={gap:(M[L]/ma(L)-1)*100,on:M[L]>ma(L),hist:[]};for(let t=Math.max(19,L-19);t<=L;t++)mkt.hist.push((M[t]/ma(t)-1)*100);
  const val=X.filter(x=>x.r[L]!=null);mkt.up=val.length?val.filter(x=>x.r[L]>0).length/val.length*100:null;mkt.n=val.length;
  // 묶음 순위(과거 날짜까지)
  const g=[...G.values()];g.forEach(o=>{o.x=o.m.map(c=>by.get(c));o.z=cumOf(o.x);});
  const rankAt=t=>{const a=g.map(o=>ex(o.z,t,LB.W));return a.map(v=>v==null?null:a.filter(w=>w>v).length+1);};
  const RK=[];for(let t=LB.W;t<T;t++)RK[t]=rankAt(t);
  const tot=X.reduce((a,x)=>a+(x.am||0),0);
  // 종목 20일 시장 대비
  X.forEach(x=>{const z=[0];for(let t=1;t<T;t++)z[t]=z[t-1]+(x.r[t]==null?0:Math.log1p(x.r[t]));x.rs=ex(z,L,LB.W);x.rs5=ex(z,L,5);
    const q=x.p.slice(-10);x.m10=q.length===10&&q.every(v=>v!=null)?q.reduce((a,b)=>a+b,0)/10:null;x.px=x.p[L];x.d=x.r[L]==null?null:x.r[L]*100;x.gid=of[x.c]||null;x.amt=x.am==null||live&&!x.q?null:x.am/1e8;});
  g.forEach((o,i)=>{o.rs=ex(o.z,L,LB.W);o.rs5=ex(o.z,L,5);o.rk=RK[L][i];o.rk5=RK[L-5]?RK[L-5][i]:null;
    o.st=0;for(let t=L;t>=LB.W&&RK[t]&&RK[t][i]!=null&&RK[t][i]<=LB.TOP;t--)o.st++;o.stMax=L-LB.W+1;
    o.line=[];for(let t=L-LB.W;t<=L;t++)o.line.push((Math.exp(o.z[t]-o.z[L-LB.W])-Math.exp(mc[t]-mc[L-LB.W]))*100);
    const v=o.x.filter(x=>x.r[L]!=null);o.d=v.length?mean(o.x,L)*100:null;o.nv=v.length;o.up=v.filter(x=>x.r[L]>0).length;
    o.amt=tot?o.x.reduce((a,x)=>a+(x.am||0),0)/1e8:null;const sh=o.x.reduce((a,x)=>a+(x.sh||0),0);o.flow=tot&&sh?o.amt*1e8/tot*100/sh:null;
    for(const k of ["f5","i5","f20","i20"])o[k]=o.x.reduce((a,x)=>a+(x[k]||0),0);
    const s=o.x.slice().sort((a,b)=>b.rs-a.rs);s.forEach(x=>x.gr=s.filter(y=>y.rs>x.rs).length+1);o.x=s;});
  g.sort((a,b)=>a.rk-b.rk);const gOf=new Map(g.map(o=>[o.id,o]));
  // 후보와 빠진 이유
  const pick=[],cnt={};
  const why=x=>{const o=gOf.get(x.gid);if(!o)return {k:"none",t:"5종목 이상인 업종이나 내 테마에 들어 있지 않습니다"};
    if(o.rk>LB.TOP)return {k:"group",t:`${o.name} ${o.rk}위. ${LB.TOP}위까지만 고릅니다`};
    if(x.gr>LB.K)return {k:"rank",t:`${o.name} 안에서 ${x.gr}위. ${LB.K}위까지만 고릅니다`};
    if(!(x.rs>0))return {k:"weak",t:"20일 동안 시장보다 약했습니다"};
    if(x.a20==null)return {k:"amt",t:"상장한 지 20거래일이 안 돼 거래대금을 평가할 수 없습니다"};
    if(x.a20<LB.AMT)return {k:"amt",t:`하루 평균 거래대금 ${Math.round(x.a20)}억. 기준은 ${LB.AMT}억입니다`};
    if(x.px==null)return {k:"halt",t:"오늘 시세가 없습니다"};
    if(x.d!=null&&x.d>=LB.CHG)return {k:"limit",t:"상한가 근처라 사기 어렵습니다"};
    return null;};
  X.slice().sort((a,b)=>b.rs-a.rs).forEach(x=>{const w=why(x);if(w){x.out=w;return;}
    if((cnt[x.gid]||0)>=LB.PER){x.out={k:"per",t:`${gOf.get(x.gid).name}에서 이미 ${LB.PER}종목을 골랐습니다`};return;}
    if(pick.length>=LB.N){x.out={k:"full",t:"조건은 맞지만 5자리가 찼습니다. 다음 순번입니다"};return;}
    cnt[x.gid]=(cnt[x.gid]||0)+1;pick.push(x);});
  pick.forEach(x=>{const s=x.px*(1-LB.STOP/100);x.sell=x.m10!=null&&x.m10>s&&x.m10<x.px?x.m10:s;x.sellBy=x.sell===s?"stop":"ma";x.gap=x.m10!=null?(x.px/x.m10-1)*100:null;x.g=gOf.get(x.gid);});
  return {live,day:live?qday:B.d,mkt,groups:g,small:small.map(o=>{const A=o.m.map(c=>by.get(c)),z=cumOf(A);return {name:o.name,n:A.length,rs:ex(z,L,20),rs5:ex(z,L,5),d:mean(A,L)*100,up:A.filter(x=>x.r[L]>0).length,mine:true};}),X,by,pick};
}
/*LB-CALC:끝*/
/* 살 종목: 상황판 조건을 통과한 종목을 20일 상승 순으로, 이미 든 종목까지 세어 모두 maxHold 개 · 묶음당 LB.PER 개까지. skip(code) 가 이유를 주면 건너뛰고 다음 순위 */
function choose(R, { held = [], skip = () => null, maxHold = LB.N } = {}) {
  const cnt = {}, pass = [], out = []; for (const c of held) { const x = R.by.get(c); if (x && x.gid) cnt[x.gid] = (cnt[x.gid] || 0) + 1; }
  let room = Math.max(0, maxHold - held.length);
  const list = R.X.filter(x => !x.out || x.out.k === 'per' || x.out.k === 'full').sort((a, b) => b.rs - a.rs || (a.c < b.c ? -1 : 1));
  for (const x of list) {
    const g = R.groups.find(o => o.id === x.gid), w = held.includes(x.c) ? '이미 보유 중(이 전략)' : skip(x.c);
    const why = w || ((cnt[x.gid] || 0) >= LB.PER ? `${g.name} 묶음은 이미 ${LB.PER}종목` : room <= 0 ? `최대 ${maxHold}종목 보유` : null);
    if (why) { out.push({ x, g, why }); continue; }
    cnt[x.gid] = (cnt[x.gid] || 0) + 1; room--; pass.push({ x, g });
  }
  return { pass, out, n: list.length };
}
const f0 = v => Math.round(v).toLocaleString('ko-KR');
function reasons({ x, g }, mkt) {
  return [`${g.name}${g.mine ? '(내 테마)' : ''} 20일 강세 ${g.rk}위(시장 대비 ${g.rs >= 0 ? '+' : ''}${g.rs.toFixed(1)}%p) 안에서 ${x.gr}위`, `종목 20일 시장 대비 +${x.rs.toFixed(0)}%p · 하루 평균 거래대금 ${f0(x.a20)}억`, `시장: 추적 종목 평균이 20일선보다 +${mkt.gap.toFixed(1)}%`];
}
module.exports = { LB, lbCalc, choose, reasons };
