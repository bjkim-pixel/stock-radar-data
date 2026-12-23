const fs=require('fs'),assert=require('assert');
const html=fs.readFileSync(require('path').join(__dirname,'../../web/index.html'),'utf8');
const src=html.slice(html.indexOf('/*DET-CALC-START*/'),html.indexOf('/*DET-CALC-END*/'));assert.ok(src.length>400,'calc block');
const m=new Function(src+';return {DET_PER,DET_PER_DEF,detPeriodStart,detDayNet,detWtTop,detSpanNet,detLeadState,detFlowLast,detBase,detLead};')();
const t=(n,f)=>{try{f();console.log('PASS',n);}catch(e){console.log('FAIL',n,e.message);process.exitCode=1;}};
// 거래일 N개짜리 가짜 이력: 날짜는 2026-01-01부터 1일씩(주말 무관), 종가 100씩 증가
const mk=(n,fn)=>Array.from({length:n},(_,i)=>{const d=new Date(Date.UTC(2026,0,1+i)).toISOString().slice(0,10);
  const base={trade_date:d,close:1000+i*10,volume:1000,trade_amount:1000*(1000+i*10),market_cap:1e12,weight_per_share:0,
    foreign_cum:0,inst_cum:0,fin_inv_cum:0,inv_trust_cum:0,pension_cum:0,pe_cum:0,corp_other_cum:0,individual_cum:0};
  return Object.assign(base,fn?fn(i):{});});

t('기본 기간은 6개월(126)',()=>{assert.equal(m.DET_PER_DEF,'126');assert.deepEqual(m.DET_PER.map(x=>x[0]),['21','63','126','all']);});
t('기간 시작일: 최근 N거래일, 전체는 첫날, 이력 부족하면 첫날',()=>{
  const r=mk(200);
  assert.equal(m.detPeriodStart(r,'21'),r[179].trade_date);
  assert.equal(m.detPeriodStart(r,'63'),r[137].trade_date);
  assert.equal(m.detPeriodStart(r,'126'),r[74].trade_date);
  assert.equal(m.detPeriodStart(r,'all'),r[0].trade_date);
  const s=mk(30);assert.equal(m.detPeriodStart(s,'126'),s[0].trade_date);
  assert.equal(m.detPeriodStart([],'126'),null);
});
t('일별 순매수 = 누적 전일 차이, 기타기관 = 기관 − 세부',()=>{
  const r=mk(3,i=>({foreign_cum:i*100,inst_cum:i*50,fin_inv_cum:i*10,inv_trust_cum:i*5,pension_cum:i*3,pe_cum:i*2,individual_cum:-i*150}));
  const d=m.detDayNet(r,2);
  assert.equal(d['외국인'],100);assert.equal(d['기관합계'],50);assert.equal(d['외+기 합계'],150);
  assert.equal(d['기타기관'],50-10-5-3-2);assert.equal(d['개인'],-150);
  assert.equal(m.detDayNet(r,0),null);
});
t('무게 1·2위일: 구간 안 양수만, 큰 순서',()=>{
  const w=[0,0.01,0.05,-0.2,0.03,0.04,0.02];
  const r=mk(7,i=>({weight_per_share:w[i],foreign_cum:i*1e8,inst_cum:i*5e7}));
  const top=m.detWtTop(r,r[0].trade_date,r[6].trade_date,2);
  assert.equal(top.length,2);assert.equal(top[0].i,2);assert.equal(top[1].i,5);
  assert.equal(top[0].rank,1);assert.ok(Math.abs(top[0].w-5)<1e-9);
  // 기간을 좁히면 구간 밖 날짜는 빠진다(2번째 날 제외 → 1위가 5번 날)
  const t2=m.detWtTop(r,r[3].trade_date,r[6].trade_date,2);
  assert.deepEqual(t2.map(x=>x.i),[5,4]);
  // 순위 = 기간 안 크기순(날짜 무관)
  const w2=[0.04,0.09,0.01,0.03,0.02];const r2=mk(5,i=>({weight_per_share:w2[i],foreign_cum:i*1e8,inst_cum:i*5e7}));
  assert.deepEqual(m.detWtTop(r2,r2[0].trade_date,r2[4].trade_date,2).map(x=>x.i),[1,0]);
  const w3=[0.04,0.01,0.09];const r3=mk(3,i=>({weight_per_share:w3[i],foreign_cum:i*1e8,inst_cum:i*5e7}));
  assert.deepEqual(m.detWtTop(r3,r3[0].trade_date,r3[2].trade_date,2).map(x=>x.i),[2,0]);   // 1위가 마지막 날이면 2위는 기간 안 다음으로 큰 날
  assert.equal(m.detWtTop(r,'2099-01-01','2099-12-31',2).length,0);
  // 1~3위 = 크기순
  const w4=[0.02,0.09,0.01,0.05,0.03];const r4=mk(5,i=>({weight_per_share:w4[i],foreign_cum:i*1e8,inst_cum:i*5e7}));
  const t4=m.detWtTop(r4,r4[0].trade_date,r4[4].trade_date,3);
  assert.deepEqual(t4.map(x=>[x.rank,x.i]),[[1,1],[2,3],[3,4]]);
  const w5=[0.02,0.05,0.09];const r5=mk(3,i=>({weight_per_share:w5[i],foreign_cum:i*1e8,inst_cum:i*5e7}));
  assert.deepEqual(m.detWtTop(r5,r5[0].trade_date,r5[2].trade_date,3).map(x=>[x.rank,x.i]),[[1,2],[2,1],[3,0]]);
});
t('구간 순매수·매집/이탈 판정',()=>{
  const r=mk(5,i=>({foreign_cum:[0,10,30,25,20][i]*1e8,inst_cum:0,pension_cum:[0,5,5,5,8][i]*1e8}));
  const sp=m.detSpanNet(r,2,4);assert.equal(sp['외국인'],-10e8);assert.equal(sp['연기금'],3e8);
  assert.equal(m.detLeadState(100,20).k,'add');assert.equal(m.detLeadState(100,-5).k,'hold');
  assert.equal(m.detLeadState(100,-30).k,'part');assert.equal(m.detLeadState(100,-80).k,'most');
  assert.equal(m.detLeadState(100,-150).k,'out');assert.equal(m.detLeadState(0,5).k,'none');
});
t('주체별 평균 단가 = 순매수대금 ÷ (순매수대금×거래량÷거래대금) = 거래대금÷거래량',()=>{
  const r=mk(4,i=>({weight_per_share:i===2?0.05:0,volume:2000,trade_amount:2000*1234,foreign_cum:i*6e9,inst_cum:i*4e9,individual_cum:-i*1e10}));
  const x=m.detWtTop(r,r[0].trade_date,r[3].trade_date,1)[0];
  assert.equal(x.i,2);assert.equal(x.amt,2000*1234);assert.equal(x.vwap,1234);
  const fi=x.subj.find(s=>s.nm==='외+기 합계'),fo=x.subj.find(s=>s.nm==='외국인');
  assert.equal(fi.net,1e10);assert.ok(Math.abs(fi.sh-1e10*2000/(2000*1234))<1e-6);
  assert.ok(Math.abs(fi.avg-1234)<1e-6);assert.ok(Math.abs(fo.avg-1234)<1e-6);
  assert.ok(Math.abs(fi.pct-1e10/(2000*1234)*100)<1e-6);
});
t('순매도 주체는 평균단가 없음(null), 거래대금 0이면 주식수·단가 없음',()=>{
  const r=mk(3,i=>({weight_per_share:i===2?0.05:0,foreign_cum:i*1e9,inst_cum:i*1e9,individual_cum:-i*5e9}));
  const x=m.detWtTop(r,r[0].trade_date,r[2].trade_date,1)[0],ind=x.subj.find(s=>s.nm==='개인');
  assert.ok(ind.net<0);assert.equal(ind.avg,null);
  const z=mk(3,i=>({weight_per_share:i===2?0.05:0,trade_amount:0,foreign_cum:i*1e9}));
  const y=m.detWtTop(z,z[0].trade_date,z[2].trade_date,1)[0];
  assert.equal(y.vwap,null);assert.equal(y.amt,null);assert.ok(y.subj.every(s=>s.sh==null&&s.avg==null));
});
t('첫 행이 1위여도(전일 없음) 죽지 않는다',()=>{
  const r=mk(3,i=>({weight_per_share:i===0?0.09:0}));
  const x=m.detWtTop(r,r[0].trade_date,r[2].trade_date,1)[0];
  assert.equal(x.i,0);assert.deepEqual(x.subj,[]);
});

{const f=new Function(src+';return {detAvgBuy};')();
const mk2=(cum,ta,vol)=>({individual_cum:cum,trade_amount:ta,volume:vol,close:10,foreign_cum:0,inst_cum:0,fin_inv_cum:0,inv_trust_cum:0,pension_cum:0,pe_cum:0,corp_other_cum:0});
const rr=[mk2(0,1000,100),mk2(100,1000,100),mk2(50,2000,100),mk2(150,2000,100)];
t('detAvgBuy: 순매수한 날만 일 평균가로 가중',()=>{const v=f.detAvgBuy(rr,1,3,'개인');assert.ok(Math.abs(v-200/(100/10+100/20))<1e-9,String(v));assert.equal(f.detAvgBuy(rr,2,2,'개인'),null);});}

/* 2026-12-23: 주도세력 3개월·1개월·1주일, 장중(오늘 수급 0) 처리 */
const mk2=(n,f)=>{const c={};return mk(n,i=>{const d=f(i)||{};for(const k of ['foreign_cum','inst_cum','inv_trust_cum','pension_cum','individual_cum'])c[k]=(c[k]||0)+(d[k]||0)*1e8;return {...c};});};
t('오늘 수급이 비면 전날을 기준으로',()=>{
  const r=mk2(30,i=>i===29?{}:{foreign_cum:1,individual_cum:-1});
  assert.equal(m.detFlowLast(r),28);assert.equal(m.detFlowLast(r.slice(0,29)),28);
});
t('주도세력 = 기간 순매수 합계 최대 주체(첫날 포함), 1주일은 수급 있는 5거래일',()=>{
  const r=mk2(100,i=>i===99?{}:{foreign_cum:i<80?5:-1,pension_cum:i>=78?3:0,inst_cum:i>=78?3:0});
  const a=m.detLead(r,63);assert.equal(a.top.nm,'외국인');assert.equal(a.from,r[37].trade_date);assert.equal(Math.round(a.top.v),43*5-19);
  const b=m.detLead(r,21);assert.equal(b.top.nm,'연기금');assert.equal(Math.round(b.top.v),60);assert.equal(b.lab,'매수 추세');
  const c=m.detLead(r,5);assert.equal(c.from,r[94].trade_date);assert.equal(c.to,r[98].trade_date);assert.equal(Math.round(c.top.v),15);assert.equal(c.top.days,5);
});
t('기간 기준점 = 전날, 이력 첫날이면 0',()=>{const r=mk2(12,()=>({foreign_cum:1}));assert.equal(m.detBase(r,r[5]),r[4]);assert.equal(m.detBase(r,r[0]).foreign_cum,0);});
