# -*- coding: utf-8 -*-
"""DART OpenAPI → gov_board / gov_owner / gov_major / gov_summary. 사용법: python 137_governance_collect.py [종목수 제한]
- 대상: stocks(is_active, STOCK). 종목별 최신 정기보고서(2026 3Q→반기→1Q→2025 사업보고서 순으로 데이터가 있는 것)를 찾아
  임원현황(exctvSttus)·최대주주현황(hyslrSttus)·소액주주(mrhlSttus)·자기주식(tesstkAcqsDspsSttus)을 저장. 같은 보고서(rcept_no)면 건너뜀.
- 5% 대량보유(majorstock)는 보고자별 최신 1건씩 매번 갱신(지분율 5% 이상만).
- 이사회 = 등기이사 중 사내이사·기타비상무이사(사외이사/독립이사·감사·미등기 제외). 개인 보유주식 = 최대주주·특수관계인 표에서 이름이 같은 행."""
import os,sys,io,re,time,zipfile,json,datetime as dt,requests,psycopg2,xml.etree.ElementTree as ET
import kis_http   # 연결 재사용·초당 제한 공유(2026-12-23)
KEY=os.environ["DART_API_KEY"].strip(); LIMIT=int(sys.argv[1]) if len(sys.argv)>1 and sys.argv[1].isdigit() else 0
B="https://opendart.fss.or.kr/api/"; calls=0; T0=time.time()
def api(ep,**p):
    global calls
    time.sleep(0.1)
    for _ in range(3):
        try:
            r=requests.get(B+ep,params={"crtfc_key":KEY,**p},timeout=40); calls+=1; return r
        except Exception: time.sleep(1.5)
    raise RuntimeError("DART 요청 실패 "+ep)
@kis_http.memo
def js(ep,**p):
    j=api(ep+".json",**p).json()
    if j.get("status")=="020": raise SystemExit("DART 호출 한도 초과(020)")
    return j.get("list") or [] if j.get("status")=="000" else []
def num(v):
    try: return float(str(v).replace(",","").replace("%","").strip())
    except: return None
def d10(s):
    try: return dt.date.fromisoformat(str(s)[:10])
    except: return None
def nm_key(s): return re.sub(r"\s+","",s or "")
def is_common(k):   # 주식 종류 표기가 회사마다 다름('보통주', '의결권 있는 주식', '보통주식' 등) → 보통주(의결권 있는 주식)로 묶음
    x=re.sub(r"\s+","",k or "").replace("보퉁","보통")
    return bool(re.search(r"보통|의결권이?있",x)) and not re.search(r"의결권없|우선",x)
conn=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit=True; cur=conn.cursor()
cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"137_governance.sql"),encoding="utf-8").read())
cur.execute("select code from stocks where is_active and security_type='STOCK' order by code"); codes=[r[0] for r in cur.fetchall()]
if LIMIT: codes=codes[:LIMIT]
FORCE_CODES=[c for a in sys.argv if a.startswith("--codes=") for c in a[8:].split(",") if c]   # 이 종목만, 같은 보고서여도 다시 저장
if FORCE_CODES: codes=[c for c in codes if c in FORCE_CODES]
z=zipfile.ZipFile(io.BytesIO(api("corpCode.xml").content)); x=ET.fromstring(z.read(z.namelist()[0]))
CC={(e.findtext("stock_code") or "").strip():e.findtext("corp_code") for e in x.iter("list")}
cur.execute("select code,rcept_no from gov_summary"); seen=dict(cur.fetchall())
y=dt.date.today().year
CAND=[(str(y),"11014"),(str(y),"11012"),(str(y),"11013"),(str(y-1),"11011"),(str(y-1),"11014")]
sample={}; n_new=n_skip=n_nocorp=n_nodata=0
if "--fix-small" in sys.argv:   # 소액주주 비율만 다시 채움(저장된 기준일에서 보고서 코드를 역산)
    RC={(3,31):"11013",(6,30):"11012",(9,30):"11014",(12,31):"11011"}; fixed=0
    cur.execute("select code,stlm_dt from gov_summary where stlm_dt is not null"); rows=cur.fetchall()
    for code,stl in rows:
        cc=CC.get(code); rc=RC.get((stl.month,stl.day))
        if not cc or not rc: continue
        ml=js("mrhlSttus",corp_code=cc,bsns_year=str(stl.year),reprt_code=rc)
        if len(sample)<3 and ml: sample[code]=ml[:3]
        sm=next((m for m in ml if "소액" in (m.get("se") or "")),ml[0] if ml else None)
        if not sm: continue
        cur.execute("update gov_summary set small_holders=%s,small_holders_rate=%s,small_shares_rate=%s,issued_shares=coalesce(%s,issued_shares) where code=%s",
          (num(sm.get("shrholdr_co")),num(sm.get("shrholdr_rate")),num(sm.get("hold_stock_rate")),num(sm.get("stock_tot_co")),code)); fixed+=1
    cur.execute("select count(*),count(small_shares_rate),count(small_holders_rate) from gov_summary")
    rep=f"# 소액주주 보정\n- 갱신 {fixed} · API {calls}회\n- gov_summary (행, 소액주식비율 채움, 소액주주비율 채움): {cur.fetchone()}\n\n```\n"+json.dumps(sample,ensure_ascii=False,indent=1)[:3000]+"\n```\n"
    open("gov_report.md","w",encoding="utf-8").write(rep); print(rep); sys.exit(0)
def isCorp(n): return bool(re.search(r"\(주\)|㈜|주식회사|유한|합자|조합|재단|공사|은행|증권|펀드|투자|홀딩스|Ltd|Inc|Corp|Fund|Capital|LLC|L\.P|파트너스|코퍼레이션",n or "",re.I)) or len(nm_key(n))>=5
def pre(code):   # 종목마다 꼭 부르는 두 가지만 미리 받음(임원현황·대량보유)
    cc=CC.get(code)
    if not cc: return
    for yr,rc in CAND:
        if js("exctvSttus",corp_code=cc,bsns_year=yr,reprt_code=rc): break
    js("majorstock",corp_code=cc)
for ci,code in enumerate(kis_http.ahead(codes,pre)):
    if ci%25==0: print(f'{ci}/{len(codes)} {time.time()-T0:.0f}s calls={calls}',flush=True)
    cc=CC.get(code)
    if not cc: n_nocorp+=1; continue
    ex=None
    for yr,rc in CAND:
        L=js("exctvSttus",corp_code=cc,bsns_year=yr,reprt_code=rc)
        if L: ex=(yr,rc,L); break
    # 5% 대량보유: 보고자별 최신 1건
    mj=js("majorstock",corp_code=cc); best={}
    for it in sorted(mj,key=lambda i:(i.get("rcept_dt",""),i.get("rcept_no",""))): best[nm_key(it.get("repror"))]=it
    cur.execute("delete from gov_major where code=%s",(code,))
    for k,it in best.items():
        rt=num(it.get("stkrt"))
        if rt is None or rt<5: continue
        cur.execute("insert into gov_major(code,repror,rcept_dt,rcept_no,report_tp,shares,rate,rate_chg,reason) values(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
          (code,it.get("repror"),d10(it.get("rcept_dt")),it.get("rcept_no"),it.get("report_tp"),num(it.get("stkqy")),rt,num(it.get("stkrt_irds")),(it.get("report_resn") or "")[:300]))
    if not ex: n_nodata+=1; continue
    yr,rc,EL=ex; rno=EL[0].get("rcept_no")
    if seen.get(code)==rno and not FORCE_CODES: n_skip+=1; continue
    hs=js("hyslrSttus",corp_code=cc,bsns_year=yr,reprt_code=rc)
    ml=js("mrhlSttus",corp_code=cc,bsns_year=yr,reprt_code=rc)
    ts=js("tesstkAcqsDspsSttus",corp_code=cc,bsns_year=yr,reprt_code=rc)
    if code in("192820","005930") : sample[code]={"hyslr":hs[:3],"mrhl":ml[:3],"tesstk":ts[:4]}
    stl=d10(EL[0].get("stlm_dt"))
    own={}
    for h in hs:
        if not is_common(h.get("stock_knd")): continue
        own[nm_key(h.get("nm"))]=(num(h.get("trmend_posesn_stock_co")),num(h.get("trmend_posesn_stock_qota_rt")))
    cur.execute("delete from gov_board where code=%s",(code,)); cur.execute("delete from gov_owner where code=%s",(code,))
    for e in EL:
        kind=(e.get("rgist_exctv_at") or "").strip()
        if kind not in("사내이사","기타비상무이사"): continue
        o=own.get(nm_key(e.get("nm")),(None,None))
        cur.execute("insert into gov_board(code,nm,rcept_no,stlm_dt,birth_ym,ofcps,kind,fte,chrg_job,main_career,tenure_end,own_shares,own_rate) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict(code,nm) do nothing",
          (code,re.sub(r"\s+"," ",e.get("nm") or "").strip(),rno,stl,e.get("birth_ym"),re.sub(r"\s+"," ",e.get("ofcps") or "").strip(),kind,e.get("fte_at"),(e.get("chrg_job") or "").strip()[:200],(e.get("main_career") or "").strip()[:600],e.get("tenure_end_on"),o[0],o[1]))
    for h in hs:
        nmx=(h.get("nm") or "").strip()
        cur.execute("insert into gov_owner(code,nm,relate,stock_knd,rcept_no,stlm_dt,shares,rate,shares_beg,rate_beg,is_corp) values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict(code,nm,stock_knd) do nothing",
          (code,nmx,h.get("relate"),h.get("stock_knd") or "",rno,stl,num(h.get("trmend_posesn_stock_co")),num(h.get("trmend_posesn_stock_qota_rt")),num(h.get("bsis_posesn_stock_co")),num(h.get("bsis_posesn_stock_qota_rt")),isCorp(nmx) and nmx!="계"))
    sm=next((m for m in ml if "소액" in (m.get("se") or "")),ml[0] if ml else {})
    issued=num(sm.get("stock_tot_co")) if sm else None
    t1=next((t for t in ts if is_common(t.get("stock_knd")) and (t.get("acqs_mth1") or "")=="총계"),None) or next((t for t in ts if is_common(t.get("stock_knd"))),None)
    tq=num(t1.get("trmend_qy")) if t1 else None
    cur.execute("""insert into gov_summary(code,rcept_no,stlm_dt,board_rcept,small_holders,small_holders_rate,small_shares_rate,issued_shares,treasury_shares,treasury_rate,checked_at)
      values(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()) on conflict(code) do update set rcept_no=excluded.rcept_no,stlm_dt=excluded.stlm_dt,board_rcept=excluded.board_rcept,small_holders=excluded.small_holders,
      small_holders_rate=excluded.small_holders_rate,small_shares_rate=excluded.small_shares_rate,issued_shares=excluded.issued_shares,treasury_shares=excluded.treasury_shares,treasury_rate=excluded.treasury_rate,checked_at=now()""",
      (code,rno,stl,rno,num(sm.get("shrholdr_co")) if sm else None,num(sm.get("shrholdr_rate")) if sm else None,num(sm.get("hold_stock_rate")) if sm else None,issued,tq,(tq/issued*100 if tq is not None and issued else None)))
    n_new+=1
rep=f"# 지배구조 수집 결과\n- 종목 {len(codes)} · 신규/갱신 {n_new} · 동일 보고서 건너뜀 {n_skip} · 정기보고서 없음 {n_nodata} · corp_code 없음 {n_nocorp} · API {calls}회 · {time.time()-T0:.0f}초\n"
for t in ["gov_board","gov_owner","gov_major","gov_summary"]:
    cur.execute(f"select count(*),count(distinct code) from {t}"); rep+=f"- {t}: {cur.fetchone()}\n"
cur.execute("select nm,ofcps,kind,fte,own_shares,own_rate from gov_board where code='192820' order by nm"); rep+="\n## 코스맥스 이사회\n```\n"+"\n".join(map(str,cur.fetchall()))+"\n```\n"
cur.execute("select nm,relate,stock_knd,shares,rate,is_corp from gov_owner where code='192820' order by shares desc nulls last"); rep+="\n## 코스맥스 주주\n```\n"+"\n".join(map(str,cur.fetchall()))+"\n```\n"
cur.execute("select * from gov_summary where code in('192820','005930')"); rep+="\n## 요약\n```\n"+"\n".join(map(str,cur.fetchall()))+"\n```\n"
cur.execute("select code,repror,rate,rcept_dt from gov_major where code in('192820','005930') order by code,rate desc"); rep+="\n## 5% 보유자\n```\n"+"\n".join(map(str,cur.fetchall()))+"\n```\n"
rep+="\n## 원본 샘플\n```\n"+json.dumps(sample,ensure_ascii=False,indent=1)[:3500]+"\n```\n"
open("gov_report.md","w",encoding="utf-8").write(rep); print(rep)
