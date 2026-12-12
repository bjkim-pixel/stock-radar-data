# -*- coding: utf-8 -*-
"""4단계: (1) 사업보고서 배당에 관한 사항(alotMatter) → stock_div_dart 3년치  (2) 최대주주 현황(hyslrSttus) → gov_owner_hist 보고서 기준일별 합계 지분
사용법: python 209_owner_div.py check|apply [종목코드,쉼표]   (이미 저장된 연도·기준일은 건너뜀, FORCE=1이면 다시)
대상 보고서: 지분 = 2024 사업보고서부터 공시 기한이 지난 분기·반기·사업보고서, 배당 = 공시 기한이 지난 최신 사업보고서(당기·전기·전전기 3년)."""
import os, io, re, sys, time, zipfile, datetime as dt, requests, xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
MODE = sys.argv[1] if len(sys.argv) > 1 else "check"; ONLY = [c for c in (sys.argv[2] if len(sys.argv) > 2 else "").replace(" ", "").split(",") if c]
KEY = os.environ.get("DART_API_KEY", "").strip(); B = "https://opendart.fss.or.kr/api/"; L = []; FORCE = os.environ.get("FORCE") == "1"
def log(m=""): print(m, flush=True); L.append(str(m))
def js(ep, **p):
    for k in range(4):
        time.sleep(0.12)
        try: j = requests.get(B + ep + ".json", params={"crtfc_key": KEY, **p}, timeout=40).json(); break
        except Exception: time.sleep(1.5 * (k + 1)); j = {}
    if j.get("status") == "020": raise SystemExit("DART 호출 한도 초과(020)")
    return (j.get("list") or []) if j.get("status") == "000" else []
def num(v):
    try: return float(str(v).replace(",", "").replace("%", "").strip())
    except Exception: return None
def nz(s): return re.sub(r"\s", "", s or "")
def is_common(k):   # '보통주', '의결권 있는 주식', '보통주식', '기명식 보통주' 등 → 보통주(의결권 있는 주식)
    x = nz(k).replace("보퉁", "보통")
    return bool(re.search(r"보통|의결권이?있", x)) and not re.search(r"의결권없|우선", x)
TODAY = (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()
def due(y, rc): return {"11013": dt.date(y, 5, 16), "11012": dt.date(y, 8, 15), "11014": dt.date(y, 11, 15), "11011": dt.date(y + 1, 3, 31)}[rc]
END = {"11013": "03-31", "11012": "06-30", "11014": "09-30", "11011": "12-31"}
OREP = [(2024, "11011")] + [(y, rc) for y in range(2025, TODAY.year + 1) for rc in ("11013", "11012", "11014", "11011") if due(y, rc) <= TODAY]
DY = max(y for y, rc in OREP if rc == "11011")   # 최신 사업보고서 연도
def owner(rows):
    """보통주(또는 의결권 있는 주식) 기준 합계 지분율과 최대 보유자"""
    com = [r for r in rows if is_common(r.get("stock_knd"))]
    if not com: return None
    tot = next((r for r in com if nz(r.get("nm")) in ("계", "합계")), None)
    ppl = [r for r in com if nz(r.get("nm")) not in ("계", "합계") and num(r.get("trmend_posesn_stock_qota_rt")) is not None]
    rate = num(tot.get("trmend_posesn_stock_qota_rt")) if tot else (round(sum(num(r["trmend_posesn_stock_qota_rt"]) for r in ppl), 2) if ppl else None)
    sh = num(tot.get("trmend_posesn_stock_co")) if tot else None
    top = max(ppl, key=lambda r: num(r["trmend_posesn_stock_qota_rt"])) if ppl else None
    return {"rate": rate, "shares": int(sh) if sh is not None else None, "top_nm": top and (top.get("nm") or "").strip(), "top_rate": top and num(top["trmend_posesn_stock_qota_rt"]),
            "stlm": (rows[0].get("stlm_dt") or "")[:10], "rcept_no": rows[0].get("rcept_no")}
PREF = {"005935": "005930"}   # 우선주 → 같은 회사 보통주 코드(배당은 우선주 주당배당·수익률, 지분 추이는 저장 안 함)
def divs(rows, knd=("보통주", "")):
    """alotMatter → {연도: 값} (당기·전기·전전기)"""
    def row(pred, knd=None):
        c = [r for r in rows if pred(nz(r.get("se"))) and (knd is None or nz(r.get("stock_knd")) in knd)]
        return c[0] if c else None
    dps = row(lambda s: "주당현금배당금" in s, knd); yl = row(lambda s: "현금배당수익률" in s, knd)
    po = row(lambda s: "현금배당성향" in s and "연결" in s) or row(lambda s: "현금배당성향" in s)
    tt = row(lambda s: "현금배당금총액" in s)
    if not any((dps, yl, po, tt)): return {}
    out = {}
    for off, f in ((0, "thstrm"), (1, "frmtrm"), (2, "lwfr")):
        g = lambda r: num(r.get(f)) if r else None
        v = {"dps": g(dps), "payout": g(po), "yield": g(yl), "total": None if g(tt) is None else round(g(tt) / 100, 1), "rcept_no": rows[0].get("rcept_no")}   # 백만원 → 억원
        if dps and v["dps"] is None and (dps.get(f) or "").strip() in ("-", "0", ""): v["dps"] = 0.0   # '-' = 그해 배당 없음
        if dps: out[DY - off] = v
    return out
if __name__ == "__main__":
    import psycopg2
    from psycopg2.extras import execute_values
    z = zipfile.ZipFile(io.BytesIO(requests.get(B + "corpCode.xml", params={"crtfc_key": KEY}, timeout=90).content)); x = ET.fromstring(z.read(z.namelist()[0]))
    CC = {i.findtext("stock_code").strip(): i.findtext("corp_code") for i in x.iter("list") if (i.findtext("stock_code") or "").strip()}
    conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "209_owner_div.sql"), encoding="utf-8").read())
    cur.execute("select code,name from stocks where is_active and security_type='STOCK' order by code"); ST = cur.fetchall()
    if ONLY: ST = [s for s in ST if s[0] in ONLY]
    cur.execute("select code, stlm_dt::text from gov_owner_hist"); HO = set(cur.fetchall())
    cur.execute("select code, year from stock_div_dart"); HD = set(cur.fetchall())
    def work(code):
        base = PREF.get(code); corp = CC.get(base or code); o = []; d = {}
        if not corp: return o, d, "corp_code 없음"
        if base:
            if FORCE or (code, DY) not in HD:
                d = divs(js("alotMatter", corp_code=corp, bsns_year=str(DY), reprt_code="11011"), ("우선주",))
            return o, d, None
        for y, rc in OREP:
            if not FORCE and (code, f"{y}-{END[rc]}") in HO: continue
            rows = js("hyslrSttus", corp_code=corp, bsns_year=str(y), reprt_code=rc)
            r = owner(rows) if rows else None
            if r: o.append(r)
        if FORCE or (code, DY) not in HD:
            d = divs(js("alotMatter", corp_code=corp, bsns_year=str(DY), reprt_code="11011"))
        return o, d, None
    O = {}; D = {}; why = {}
    with ThreadPoolExecutor(4) as ex:
        fut = {ex.submit(work, c): c for c, _ in ST}
        for i, f in enumerate(as_completed(fut), 1):
            c = fut[f]
            try: o, d, w = f.result()
            except SystemExit: raise
            except Exception as e: o, d, w = [], {}, f"오류 {type(e).__name__}"
            O[c], D[c] = o, d
            if w: why[c] = w
            if i % 25 == 0: print(i, len(ST), flush=True)
    names = dict(ST)
    orows = [(c, r["stlm"], r["rcept_no"], r["rate"], r["shares"], r["top_nm"], r["top_rate"]) for c, lst in O.items() for r in lst if r["stlm"]]
    drows = [(c, y, v["dps"], v["payout"], v["yield"], v["total"], v["rcept_no"]) for c, dd in D.items() for y, v in dd.items()]
    log(f"# 지분 추이·배당 3년 ({MODE}) · 대상 {len(ST)} · 지분 행 {len(orows)} · 배당 행 {len(drows)} · 배당 기준 사업보고서 {DY}년")
    log(f"지분 행이 없는 종목 {sum(1 for c in O if not O[c] and not any(k[0]==c for k in HO))} · 배당 행이 없는 종목 {sum(1 for c in D if not D[c] and (c, DY) not in HD)} · 사유 {why}")
    if len(ST) <= 8:
        for c, _ in ST:
            log(f"\n## {names[c]} {c}")
            for r in sorted(O.get(c, []), key=lambda r: r["stlm"]): log(f"  지분 {r['stlm']} 합계 {r['rate']}% · 최대 {r['top_nm']} {r['top_rate']}%")
            for y, v in sorted(D.get(c, {}).items()): log(f"  배당 {y}년 DPS {v['dps']}원 · 배당성향 {v['payout']}% · 수익률 {v['yield']}% · 총액 {v['total']}억")
    if MODE == "apply":
        if orows: execute_values(cur, """insert into gov_owner_hist(code,stlm_dt,rcept_no,rate,shares,top_nm,top_rate) values %s on conflict(code,stlm_dt) do update set
            rcept_no=excluded.rcept_no,rate=excluded.rate,shares=excluded.shares,top_nm=excluded.top_nm,top_rate=excluded.top_rate,updated_at=now()""", orows)
        if drows: execute_values(cur, """insert into stock_div_dart(code,year,dps,payout,yield,total,rcept_no) values %s on conflict(code,year) do update set
            dps=excluded.dps,payout=excluded.payout,yield=excluded.yield,total=excluded.total,updated_at=now()""", drows)
        log(f"저장 완료 · 지분 {len(orows)} · 배당 {len(drows)}")
    open("owner_div.md", "w", encoding="utf-8").write("\n".join(L))
