# -*- coding: utf-8 -*-
"""DART 전체 재무제표(fnlttSinglAcntAll)에서 재무상태표·현금흐름 주요 항목을 분기별로 저장 (표 stock_fin_bs, 단위 억원).
사용법: python 207_dart_bs.py check [종목코드,쉼표]  → DB 변경 없이 계산값 출력(+DART 재무지표 부채비율·유동비율과 대조)
        python 207_dart_bs.py apply [종목코드,쉼표]  → 저장(이미 저장된 분기는 건너뜀, FORCE=1이면 다시 계산)
대상: 12월 결산 종목, 2024Q4~공시 기한이 지난 최신 분기. 연결/별도 기준은 stock_earnings.fs_div(206이 정한 것)를 따르고, 없으면 연결→별도 순.
현금흐름은 누적으로 공시되므로 분기 3개월 = 누적 차이, 최근 4분기(TTM) = 직전 연간 + 당기 누적 − 전기 같은 기간 누적."""
import os, io, re, sys, time, zipfile, datetime, requests, psycopg2, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from psycopg2.extras import execute_values
MODE = sys.argv[1] if len(sys.argv) > 1 else "check"; ONLY = [c for c in (sys.argv[2] if len(sys.argv) > 2 else "").replace(" ", "").split(",") if c]
KEY = os.environ.get("DART_API_KEY", "").strip(); B = "https://opendart.fss.or.kr/api/"; L = []; FORCE = os.environ.get("FORCE") == "1"
def log(m=""): print(m, flush=True); L.append(str(m))
def api(ep, **p):
    for k in range(4):
        time.sleep(0.12)
        try: return requests.get(B + ep, params={"crtfc_key": KEY, **p}, timeout=60).json()
        except Exception: time.sleep(1.5 * (k + 1))
    return {}
def num(v):
    try: return float(str(v).replace(",", "").strip())
    except Exception: return None
TODAY = (datetime.datetime.utcnow() + datetime.timedelta(hours=9)).date()
def due(y, rc): return {"11013": datetime.date(y, 5, 16), "11012": datetime.date(y, 8, 15), "11014": datetime.date(y, 11, 15), "11011": datetime.date(y + 1, 3, 31)}[rc]
PER = {"11013": "03", "11012": "06", "11014": "09", "11011": "12"}
REP = [(2024, "11014"), (2024, "11011")] + [(y, rc) for y in range(2025, TODAY.year + 1) for rc in ("11013", "11012", "11014", "11011") if due(y, rc) <= TODAY]

# ---- 항목 고르기 ----
def first(rows, sj, ids=(), names=(), pred=None):
    for r in rows:
        if r.get("sj_div") not in sj: continue
        nm = re.sub(r"\s", "", r.get("account_nm") or "")
        if r.get("account_id") in ids or nm in names or (pred and pred(r.get("account_id") or "", nm)): return r
    return None
NODEBT = ("리스", "할인", "할증", "전환권", "신주인수권", "상환권", "파생", "이자")
def is_debt(i, nm):
    if any(w in nm for w in NODEBT): return False
    if i in ("ifrs-full_ShorttermBorrowings", "ifrs-full_LongtermBorrowings", "ifrs-full_CurrentPortionOfLongtermBorrowings", "dart_ShortTermBorrowings",
             "dart_LongTermBorrowingsGross", "dart_BondsIssued", "ifrs-full_Borrowings", "ifrs-full_CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",
             "ifrs-full_NoncurrentPortionOfNoncurrentBorrowings", "ifrs-full_BondsIssued", "ifrs-full_NotesAndDebenturesIssued"): return True
    return ("차입금" in nm or nm.endswith("사채") or "유동성장기부채" in nm or "유동성사채" in nm) and "합계" not in nm and "총계" not in nm
def extract(rows):
    bs = ("BS",); cf = ("CF",); d = {}
    def amt(r, k="thstrm_amount"): return num(r.get(k)) if r else None
    for k, ids, names in (("assets", ("ifrs-full_Assets",), ("자산총계",)), ("liab", ("ifrs-full_Liabilities",), ("부채총계",)),
                          ("equity", ("ifrs-full_Equity",), ("자본총계", "자본합계")), ("equity_p", ("ifrs-full_EquityAttributableToOwnersOfParent",), ()),
                          ("cur_assets", ("ifrs-full_CurrentAssets",), ("유동자산",)), ("cur_liab", ("ifrs-full_CurrentLiabilities",), ("유동부채",)),
                          ("cce", ("ifrs-full_CashAndCashEquivalents",), ("현금및현금성자산",)),
                          ("stfin", ("ifrs-full_ShorttermDepositsNotClassifiedAsCashEquivalents", "dart_ShortTermDepositsNotClassifiedAsCashEquivalents"), ("단기금융상품",))):
        d[k] = amt(first(rows, bs, ids, names))
    seen = set(); debt = 0.0; nd = 0
    for r in rows:
        if r.get("sj_div") != "BS": continue
        nm = re.sub(r"\s", "", r.get("account_nm") or ""); i = r.get("account_id") or ""
        if is_debt(i, nm) and (i, nm) not in seen:
            v = num(r.get("thstrm_amount"))
            if v is not None: seen.add((i, nm)); debt += v; nd += 1
    d["debt"] = debt if nd else 0.0
    ocf = first(rows, cf, ("ifrs-full_CashFlowsFromUsedInOperatingActivities",), ("영업활동현금흐름", "영업활동으로인한현금흐름", "영업활동으로부터의현금흐름"))
    ppe = first(rows, cf, ("ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",), ("유형자산의취득", "유형자산취득"))
    ia = first(rows, cf, ("ifrs-full_PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",), ("무형자산의취득", "무형자산취득"))
    d["ocf"], d["ocf_pv"] = amt(ocf), amt(ocf, "frmtrm_amount")
    cx = [abs(v) for v in (amt(ppe), amt(ia)) if v is not None]; cxp = [abs(v) for v in (amt(ppe, "frmtrm_amount"), amt(ia, "frmtrm_amount")) if v is not None]
    d["capex"] = sum(cx) if cx else None; d["capex_pv"] = sum(cxp) if cxp else None
    d["rcept_no"] = rows[0].get("rcept_no") if rows else None
    return d
def periods(R):
    """보고서별 값 → 분기별 행"""
    out = {}
    for (y, rc), d in sorted(R.items()):
        per = f"{y}{PER[rc]}"; o = {k: d[k] for k in ("assets", "liab", "equity", "equity_p", "cur_assets", "cur_liab", "debt", "rcept_no")}
        o["cash"] = None if d["cce"] is None else d["cce"] + (d["stfin"] or 0)
        for k in ("ocf", "capex"):
            cum = d[k]; prev = {"11013": None, "11012": (y, "11013"), "11014": (y, "11012"), "11011": (y, "11014")}[rc]
            if rc == "11013": q = cum
            else: pc = R.get(prev, {}).get(k); q = (cum - pc) if (cum is not None and pc is not None) else None
            if k == "capex" and q is not None and q < 0: q = None   # 누적이 줄면(재분류 등) 분기 값은 비움
            o[k] = q
            if rc == "11011": o[k + "_ttm"] = cum
            else: pa = R.get((y - 1, "11011"), {}).get(k); pv = d[k + "_pv"]; o[k + "_ttm"] = (pa + cum - pv) if None not in (pa, cum, pv) else None
        out[per] = o
    return out
def ok_rows(rows): return rows and any(r.get("sj_div") == "BS" for r in rows)

if __name__ == "__main__":
    z = zipfile.ZipFile(io.BytesIO(requests.get(B + "corpCode.xml", params={"crtfc_key": KEY}, timeout=90).content)); x = ET.fromstring(z.read(z.namelist()[0]))
    CC = {i.findtext("stock_code").strip(): i.findtext("corp_code") for i in x.iter("list") if (i.findtext("stock_code") or "").strip()}
    conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "207_fin_bs.sql"), encoding="utf-8").read())
    cur.execute("select code,name from stocks where is_active and security_type='STOCK' order by code"); ST = cur.fetchall()
    if ONLY: ST = [s for s in ST if s[0] in ONLY]
    cur.execute("select code, max(fs_div) from stock_earnings where src='dart' group by code"); FS = dict(cur.fetchall())
    cur.execute("select code, period from stock_fin_bs"); HAVE = set(cur.fetchall())
    NEED = [f"{y}{PER[rc]}" for y, rc in REP]
    def build(code):
        corp = CC.get(code)
        if not corp: return None, "corp_code 없음"
        if not FORCE and all((code, p) in HAVE for p in NEED): return None, "이미 저장"
        if not FS.get(code):
            cj = api("company.json", corp_code=corp)
            if (cj.get("acc_mt") or "").strip() != "12": return None, f"결산월 {cj.get('acc_mt')}"
        for fs in ([FS[code]] if FS.get(code) else ["CFS", "OFS"]):
            R = {}
            for y, rc in REP:
                j = api("fnlttSinglAcntAll.json", corp_code=corp, bsns_year=str(y), reprt_code=rc, fs_div=fs)
                if j.get("status") == "020": raise SystemExit("DART 호출 한도 초과(020)")
                rows = j.get("list") if j.get("status") == "000" else None
                if ok_rows(rows): R[(y, rc)] = extract(rows)
            if R: return (periods(R), fs), None
        return None, "재무제표 없음"
    res = {}; skipped = []; saved = 0
    eok = lambda v: None if v is None else round(v / 1e8, 1)
    SQL = """insert into stock_fin_bs(code,period,fs_div,rcept_no,assets,liab,equity,equity_p,cur_assets,cur_liab,cash,debt,ocf,capex,ocf_ttm,capex_ttm) values %s
          on conflict(code,period) do update set fs_div=excluded.fs_div,rcept_no=excluded.rcept_no,assets=excluded.assets,liab=excluded.liab,equity=excluded.equity,
            equity_p=excluded.equity_p,cur_assets=excluded.cur_assets,cur_liab=excluded.cur_liab,cash=excluded.cash,debt=excluded.debt,ocf=excluded.ocf,capex=excluded.capex,
            ocf_ttm=excluded.ocf_ttm,capex_ttm=excluded.capex_ttm,updated_at=now()"""
    def to_rows(c, P, fs):
        return [(c, per, fs, o["rcept_no"], *[eok(o[k]) for k in ("assets", "liab", "equity", "equity_p", "cur_assets", "cur_liab", "cash", "debt", "ocf", "capex", "ocf_ttm", "capex_ttm")])
                for per, o in P.items() if FORCE or (c, per) not in HAVE]
    buf = []
    def flush():
        global saved
        if MODE == "apply" and buf: execute_values(cur, SQL, buf); saved += len(buf)
        buf.clear()
    with ThreadPoolExecutor(4) as ex:
        fut = {ex.submit(build, c): (c, n) for c, n in ST}
        for i, f in enumerate(as_completed(fut), 1):
            c, n = fut[f]
            try: r, why = f.result()
            except SystemExit: raise
            except Exception as e: r, why = None, f"오류 {type(e).__name__} {e}"
            if r: res[c] = r; buf.extend(to_rows(c, *r))
            else: skipped.append((c, n, why))
            if i % 25 == 0: flush(); print(i, len(ST), "저장", saved, flush=True)   # 중간에 멈춰도 그때까지 저장(다음 실행은 이어서)
    flush()
    names = dict(ST); from collections import Counter
    log(f"# DART 재무상태·현금흐름 ({MODE}) · 대상 {len(ST)} · 계산 {len(res)} · 제외 {len(skipped)}")
    log("기준: " + str(Counter(fs for _, fs in res.values())))
    log("제외 사유: " + str(Counter(w.split(' ')[0] for _, _, w in skipped)))
    log("제외(이미 저장 아님): " + str([(c, n, w) for c, n, w in skipped if w != "이미 저장"][:40]))
    rows = [r for c, (P, fs) in res.items() for r in to_rows(c, P, fs)]
    log(f"저장할 행 {len(rows)}개 · 영업현금흐름 비어 있는 행 {sum(1 for r in rows if r[12] is None)} · 유동부채 비어 있는 행 {sum(1 for r in rows if r[9] is None)}")
    if len(ST) <= 8:
        for c, (P, fs) in res.items():
            log(f"\n## {names[c]} {c} ({fs})"); last = max(P)
            for per in sorted(P):
                o = P[per]; dr = (o["liab"] / o["equity"] * 100) if o["liab"] and o["equity"] else None; cr = (o["cur_assets"] / o["cur_liab"] * 100) if o["cur_assets"] and o["cur_liab"] else None
                log(f"  {per} 자산 {eok(o['assets'])} 부채 {eok(o['liab'])} 자본 {eok(o['equity'])} 부채비율 {dr and round(dr,1)} 유동비율 {cr and round(cr,1)} 현금 {eok(o['cash'])} 차입 {eok(o['debt'])} OCF {eok(o['ocf'])} CAPEX {eok(o['capex'])} OCF_TTM {eok(o['ocf_ttm'])} CAPEX_TTM {eok(o['capex_ttm'])}")
            y, m = int(last[:4]), last[4:]; rc = {v: k for k, v in PER.items()}[m]
            j = api("fnlttSinglIndx.json", corp_code=CC[c], bsns_year=str(y), reprt_code=rc, idx_cl_code="M220000")   # 안정성지표
            got = {r.get("idx_nm"): r.get("idx_val") for r in (j.get("list") or [])}
            log(f"  DART 재무지표({last}, 안정성): 부채비율 {got.get('부채비율')} · 유동비율 {got.get('유동비율')}")
    if MODE == "apply": log(f"저장 완료 {saved}행")
    open("dart_bs.md", "w", encoding="utf-8").write("\n".join(L))
