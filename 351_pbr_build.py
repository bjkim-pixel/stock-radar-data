# -*- coding: utf-8 -*-
"""삼성전자·SK하이닉스 주봉 주가(KIS 수정주가 2000~)·MDD·후행 PBR(DART 지배주주지분 ÷ 유통주식수) → pbr_mdd_weekly 저장.
PBR = 그 주 원주가(액면분할 전 가격) ÷ BPS, BPS = 직전 공시 분기말 지배주주지분 ÷ 그 공시의 유통주식수(보통+우선). 공시 접수일 이후부터 반영. 결과: pbr351.md"""
import os, io, time, zipfile, datetime, importlib, requests, psycopg2
import xml.etree.ElementTree as ET
from psycopg2.extras import execute_values
KEY = os.environ["DART_API_KEY"].strip(); B = "https://opendart.fss.or.kr/api/"
KIS_KEY = os.environ.get("KIS_APP_KEY", ""); KIS_SECRET = os.environ.get("KIS_APP_SECRET", ""); KB = "https://openapi.koreainvestment.com:9443"
CODES = {"005930": "삼성전자", "000660": "SK하이닉스"}
TODAY = datetime.date.today(); L = ["# 삼성전자·SK하이닉스 PBR/MDD 주봉 구축"]
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True; cur = con.cursor()
cur.execute("""create table if not exists public.pbr_mdd_weekly(code text not null, wk date not null, close numeric, raw_close numeric, bps numeric, pbr numeric, mdd numeric, asof date, primary key(code, wk));
alter table public.pbr_mdd_weekly enable row level security; revoke all on public.pbr_mdd_weekly from anon; grant select on public.pbr_mdd_weekly to authenticated;
drop policy if exists "read_owner" on public.pbr_mdd_weekly; create policy "read_owner" on public.pbr_mdd_weekly for select to authenticated using ((select public.is_owner()));
drop policy if exists "owner_only" on public.pbr_mdd_weekly; create policy "owner_only" on public.pbr_mdd_weekly as restrictive for select to authenticated using ((select public.is_owner()))""")
def api(ep, **p):
    time.sleep(0.05)
    for _ in range(2):
        try:
            j = requests.get(B + ep, params={"crtfc_key": KEY, **p}, timeout=25).json()
            if j.get("status") == "020": raise SystemExit("DART 호출 한도 초과(020)")
            return j
        except SystemExit: raise
        except Exception: time.sleep(2)
    return {}
z = zipfile.ZipFile(io.BytesIO(requests.get(B + "corpCode.xml", params={"crtfc_key": KEY}, timeout=90).content)); x = ET.fromstring(z.read(z.namelist()[0]))
CC = {i.findtext("stock_code").strip(): i.findtext("corp_code") for i in x.iter("list") if (i.findtext("stock_code") or "").strip()}
def num(v):
    try: return float(str(v).replace(",", "").strip())
    except Exception: return None
tok = importlib.import_module("72_kis_token").get_token_cached()
def kis_weekly(code, adj):
    out = {}; end = TODAY.strftime("%Y%m%d")
    for _ in range(60):
        time.sleep(0.3)
        try:
            j = requests.get(KB + "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", timeout=30,
                params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": "20000101", "FID_INPUT_DATE_2": end, "FID_PERIOD_DIV_CODE": "W", "FID_ORG_ADJ_PRC": adj},
                headers={"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {tok}", "appkey": KIS_KEY, "appsecret": KIS_SECRET, "tr_id": "FHKST03010100", "custtype": "P"}).json()
        except Exception: time.sleep(2); continue
        rows = [r for r in (j.get("output2") or []) if r.get("stck_bsop_date")]
        if not rows: break
        for r in rows: out[r["stck_bsop_date"]] = num(r.get("stck_clpr"))
        old = min(out); end = (datetime.datetime.strptime(old, "%Y%m%d") - datetime.timedelta(days=1)).strftime("%Y%m%d")
        if len(rows) < 100: break
    return out
from concurrent.futures import ThreadPoolExecutor
def one_report(corp, y, rc):
    j = api("fnlttSinglAcntAll.json", corp_code=corp, bsns_year=str(y), reprt_code=rc, fs_div="CFS")
    if j.get("status") != "000": j = api("fnlttSinglAcntAll.json", corp_code=corp, bsns_year=str(y), reprt_code=rc, fs_div="OFS")
    rows = j.get("list") if j.get("status") == "000" else None
    if not rows: return None, f"  - {y} {rc}: 재무제표 없음({j.get('status')} {j.get('message')})"
    eq = None
    for ids, names in ((["ifrs-full_EquityAttributableToOwnersOfParent", "ifrs_EquityAttributableToOwnersOfParent"], ["지배기업 소유주지분", "지배기업의 소유주에게 귀속되는 자본", "지배기업소유주지분", "지배기업 소유지분", "지배주주지분"]), (["ifrs-full_Equity", "ifrs_Equity"], ["자본총계", "자본 총계"])):
        for r in rows:
            if r.get("sj_div") == "BS" and (r.get("account_id") in ids or (r.get("account_nm") or "").replace(" ", "") in [n.replace(" ", "") for n in names]): eq = num(r.get("thstrm_amount")); break
        if eq: break
    rcp = str(rows[0].get("rcept_no", ""))[:8]
    s = api("stockTotqySttus.json", corp_code=corp, bsns_year=str(y), reprt_code=rc); sh = None
    if s.get("status") == "000":
        lst = s.get("list") or []
        tot = [r for r in lst if (r.get("se") or "").strip() in ("합계", "계")]
        if tot: sh = num(tot[0].get("distb_stock_co"))
        if not sh: sh = sum(num(r.get("distb_stock_co")) or 0 for r in lst if (r.get("se") or "").strip() in ("보통주", "우선주")) or None
    if eq and len(rcp) == 8: return [datetime.datetime.strptime(rcp, "%Y%m%d").date(), eq, sh, f"{y}-{rc}"], None
    return None, f"  - {y} {rc}: 값 부족 eq={eq} sh={sh} rcp={rcp}"
def reports(corp):
    jobs = [(y, rc) for y in range(2015, TODAY.year + 1) for rc, due in (("11013", datetime.date(y, 5, 16)), ("11012", datetime.date(y, 8, 15)), ("11014", datetime.date(y, 11, 15)), ("11011", datetime.date(y + 1, 3, 31))) if due <= TODAY]
    with ThreadPoolExecutor(6) as ex: res = list(ex.map(lambda t: one_report(corp, *t), jobs))
    R = sorted([r for r, _ in res if r]); L.extend(m for r, m in res if m)
    last = None
    for r in R:   # 주식수가 없는 보고서는 직전 값을 이어 씀(자사주 변동은 작음), 맨 앞이 비면 뒤쪽 첫 값
        if r[2]: last = r[2]
        else: r[2] = last
    nxt = next((r[2] for r in R if r[2]), None)
    for r in R:
        if not r[2]: r[2] = nxt
    return [tuple(r) for r in R if r[2]]
for code, nm in CODES.items():
    L.append(f"\n## {nm} {code}")
    print(code, "KIS 주봉 수집", flush=True); a = kis_weekly(code, "0"); b = kis_weekly(code, "1"); print(code, "DART 시작", len(a), len(b), flush=True)
    L.append(f"주봉 수정 {len(a)}행({min(a) if a else '-'}~) / 원 {len(b)}행")
    if not a: continue
    k0 = min(a); raw, adj = (b, a) if (b.get(k0) or 0) >= (a.get(k0) or 0) else (a, b)   # 원주가는 액면분할 전 값이 더 큼
    L.append(f"최초주 {k0}: 수정 {a.get(k0)} 원 {b.get(k0)}")
    R = reports(CC[code]); L.append(f"재무 보고서 {len(R)}개, 첫 공시 {R[0][0] if R else '-'}, 마지막 {R[-1][0] if R else '-'}")
    # 분할·무상증자 보정: 보고서의 주식수는 기말 시점 기준이라, 그 시점의 (원주가÷수정주가) 비율을 곱해 현재 주식수 기준으로 맞춘 뒤 수정주가와 비교
    ks = sorted(set(a) & set(raw))
    def kfac(pe):
        d = pe.strftime("%Y%m%d"); ok = [x for x in ks if x <= d]
        x = ok[-1] if ok else ks[0]
        return (raw[x] / adj[x]) if adj.get(x) and raw.get(x) else 1.0
    PE = {"11013": (3, 31), "11012": (6, 30), "11014": (9, 30), "11011": (12, 31)}
    R2 = []
    for r in R:
        y, rcd = r[3].split("-"); pe = datetime.date(int(y), *PE[rcd])
        R2.append((r[0], r[1], r[2] * kfac(pe), r[3]))
    R = R2
    rows = []; peak = 0
    for d in sorted(a):
        c = a[d]; rc = raw.get(d) or c
        if not c: continue
        peak = max(peak, c); mdd = (c / peak - 1) * 100
        wk = datetime.datetime.strptime(d, "%Y%m%d").date(); bps = pbr = asof = None
        use = [r for r in R if r[0] <= wk]
        if use:
            r = use[-1]; bps = r[1] / r[2]; pbr = c / bps; asof = r[0]   # 수정주가 ÷ 현재 주식수 기준 BPS
        rows.append((code, wk, c, rc, bps, pbr, mdd, asof))
    cur.execute("delete from public.pbr_mdd_weekly where code=%s", (code,))
    execute_values(cur, "insert into public.pbr_mdd_weekly(code,wk,close,raw_close,bps,pbr,mdd,asof) values %s", rows)
    L.append(f"저장 {len(rows)}행, PBR 있는 주 {sum(1 for r in rows if r[5])}, 최대낙폭 {min(r[6] for r in rows):.1f}%")
    for r in [x for x in rows if x[5]][:2] + rows[-3:]: L.append(f"  {r[1]} 수정 {r[2]:,.0f} 원 {r[3]:,.0f} BPS {r[4] and round(r[4]):,} PBR {r[5] and round(r[5],2)} MDD {r[6]:.1f}%")
open("pbr351.md", "w", encoding="utf-8").write("\n".join(L))
