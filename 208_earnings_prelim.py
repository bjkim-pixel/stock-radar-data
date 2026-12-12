# -*- coding: utf-8 -*-
"""DART 거래소 공시 중 '영업(잠정)실적(공정공시)'만 골라 본문 표에서 매출·영업이익·순이익을 읽어 stock_earnings_prelim에 저장.
사용법: python 208_earnings_prelim.py [조회 일수(기본 4)] [check|apply(기본)]
다른 거래소 공시는 저장하지 않음(데이터 양을 늘리지 않기 위해). 기재정정은 같은 분기의 새 값으로 함께 저장(화면은 가장 늦게 접수된 것을 씀)."""
import os, re, io, sys, time, zipfile, html as _h, datetime as dt, requests
B = "https://opendart.fss.or.kr/api/"; KEY = os.environ.get("DART_API_KEY", "").strip(); L = []
def log(m=""): print(m, flush=True); L.append(str(m))
def api(ep, **p):
    time.sleep(0.12)
    for _ in range(3):
        try: return requests.get(B + ep, params={"crtfc_key": KEY, **p}, timeout=40)
        except Exception: time.sleep(1.5)
    raise RuntimeError("DART 요청 실패 " + ep)
def nz(s): return re.sub(r"[\s·ㆍ]", "", s or "")
def is_prelim(nm): n = nz(nm); return "(잠정)실적" in n and "자회사" not in n   # 자회사 실적을 모회사가 대신 낸 공시는 제외
def val(s):
    s = (s or "").strip().replace(",", "").replace(" ", "")
    neg = s.startswith(("△", "-", "(")) and s not in ("-",)
    s = s.strip("△-()")
    try: v = float(s)
    except Exception: return None
    return -v if neg else v
UNIT = {"원": 1, "천원": 1e3, "백만원": 1e6, "십억원": 1e9, "억원": 1e8}
def tables(raw):
    """본문 HTML → 표의 행(셀 글자 목록) 모음"""
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", raw, re.S | re.I):
        cells = [re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
        if cells: out.append(cells)
    return out
ITEMS = (("sales", ("매출액", "수익(매출액)", "영업수익", "매출")), ("op", ("영업이익", "영업이익(손실)")),
         ("pretax", ("법인세비용차감전계속사업이익", "법인세비용차감전계속사업이익(손실)", "법인세비용차감전순이익")),
         ("ni", ("당기순이익", "당기순이익(손실)")), ("ni_parent", ("지배기업소유주지분순이익", "지배기업소유주지분당기순이익", "지배기업의소유주에게귀속되는당기순이익")))
def label(c):
    n = nz(c)
    for k, names in ITEMS:
        if n in names: return k
    return None
def parse(raw, rcept_dt):
    rows = tables(raw); text = re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", raw)))
    m = re.search(r"단위\s*[:：]?\s*(십억원|백만원|천원|억원|원)", text); unit = m.group(1) if m else None
    d = {}; item = None
    for cells in rows:
        k = label(cells[0])
        if k: item = k; rest = cells[1:]
        elif item and nz(cells[0]) in ("당해실적", "누계실적"): rest = cells
        else: continue
        if not rest: continue
        kind = nz(rest[0])
        if kind in ("당해실적", "누계실적"):
            v = val(rest[1]) if len(rest) > 1 else None
            d.setdefault(item, {})["cum" if kind == "누계실적" else "q"] = v
        else:
            d.setdefault(item, {})["q"] = val(rest[0])
    # 기간: 표 머리 '당해실적 (2026.3Q)' 같은 글자, 없으면 접수일 직전 분기말
    per = None
    if re.search(r"당해\s*실적\s*\(?\s*'?\d{2,4}\s*[.년]\s*\d{1,2}\s*월", text): return d, unit, None, False   # 월별 실적 공시
    m = re.search(r"당해\s*실적\s*\(?\s*'?((?:20)?\d\d)\s*[.년\s]*\s*([1-4])\s*(Q|분기|/4)", text)
    if m: per = f"{2000 + int(m.group(1)[-2:])}{int(m.group(2)) * 3:02d}"
    else:
        m = re.search(r"당해\s*실적\s*\(?\s*(20\d\d)\s*[.년\s]*\s*(반기|상반기|연간|4분기)", text)
        if m: per = f"{m.group(1)}{'06' if '반' in m.group(2) else '12'}"
    if not per:
        y, mo = rcept_dt.year, rcept_dt.month; q = (mo - 1) // 3
        per = f"{y}{q * 3:02d}" if q else f"{y - 1}12"
    cons = bool(re.search(r"연결\s*실적\s*내용|연결\s*재무제표\s*기준|연결\s*기준", text[:4000]))
    return d, unit, per, cons
def in_window(per, rdt):
    """분기 잠정실적은 분기말 뒤 75일 안에 나옴 — 그 밖(월별 매출·판매 공시 등)은 분기 실적으로 보지 않음"""
    y, m = int(per[:4]), int(per[4:]); end = dt.date(y, m, 30 if m in (6, 9) else 31)
    return 0 <= (rdt - end).days <= 75
if __name__ == "__main__":
    import psycopg2
    from psycopg2.extras import execute_values
    DAYS = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 4
    MODE = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else "apply"
    today = dt.date.today(); bgn = (today - dt.timedelta(days=DAYS)).strftime("%Y%m%d"); end = today.strftime("%Y%m%d")
    conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "208_earnings_prelim.sql"), encoding="utf-8").read())
    cur.execute("select code from stocks where is_active and security_type='STOCK'"); UNI = {r[0] for r in cur.fetchall()}
    cur.execute("select rcept_no from stock_earnings_prelim where parsed"); DONE = {r[0] for r in cur.fetchall()}
    F = []; pg = 1
    while True:
        j = api("list.json", bgn_de=bgn, end_de=end, pblntf_ty="I", page_no=pg, page_count=100).json()
        if j.get("status") == "020": raise SystemExit("DART 호출 한도 초과(020)")
        if j.get("status") != "000": break
        F += [d for d in j.get("list", []) if (d.get("stock_code") or "").strip() in UNI and is_prelim(d.get("report_nm"))]
        if pg >= int(j.get("total_page", 1)): break
        pg += 1
    log(f"# 잠정실적 ({MODE}) · 기간 {bgn}~{end} · 대상 공시 {len(F)}건 · 이미 읽은 것 {sum(1 for d in F if d['rcept_no'] in DONE)}")
    out = []; bad = []
    for d in F:
        if d["rcept_no"] in DONE: continue
        rdt = dt.datetime.strptime(d["rcept_dt"], "%Y%m%d").date()
        try:
            zz = zipfile.ZipFile(io.BytesIO(api("document.xml", rcept_no=d["rcept_no"]).content))
            raw = " ".join(zz.read(n).decode("utf-8", "ignore") for n in zz.namelist() if n.lower().endswith((".xml", ".html", ".htm")))
            v, unit, per, cb = parse(raw, rdt); cons = "연결" in nz(d["report_nm"]) or cb
        except Exception as e: v, unit, per, cons = {}, None, None, None; bad.append((d["stock_code"], d["corp_name"], d["report_nm"], f"{type(e).__name__}"))
        f = UNIT.get(unit or "", None)
        g = lambda k, s: (None if f is None or v.get(k, {}).get(s) is None else round(v[k][s] * f / 1e8, 1))
        ok = f is not None and per is not None and in_window(per, rdt) and g("op", "q") is not None   # 분기 잠정실적은 영업이익을 늘 적음
        if not ok: bad.append((d["stock_code"], d["corp_name"], d["report_nm"], unit, list(v)[:5]))
        out.append((d["rcept_no"], d["stock_code"].strip(), rdt, d["report_nm"].strip(), per, cons, g("sales", "q"), g("op", "q"), g("ni", "q"), g("ni_parent", "q"),
                    g("sales", "cum"), g("op", "cum"), g("ni", "cum"), unit, ok))
    log(f"읽은 공시 {len(out)}건 · 값을 읽은 것 {sum(1 for o in out if o[-1])} · 못 읽은 것 {len(bad)}")
    log("못 읽은 예: " + str(bad[:15]))
    if out:
        cur.execute("select code, period, op_profit, sales from stock_earnings where freq='Q' and src='dart' and not is_est"); CF = {(r[0], r[1]): r[2:] for r in cur.fetchall()}
        same = diff = 0; ex = []
        for o in out:
            c = CF.get((o[1], o[4]))
            if c and o[-1] and o[7] is not None and c[0] is not None:
                if abs(float(c[0]) - o[7]) <= max(1.0, 0.01 * abs(float(c[0]))): same += 1
                else: diff += 1; ex.append((o[1], o[4], o[3][:30], "잠정 영업", o[7], "확정", float(c[0]), "잠정 매출", o[6], "확정", c[1]))
        log(f"확정 실적과 대조(영업이익 ±1억·1%): 같음 {same} · 다름 {diff}")
        log("다른 예: " + str(ex[:20]))
        log("표본: " + str([o[1:9] + (o[13],) for o in out[:12]]))
    if MODE == "apply" and out:
        execute_values(cur, """insert into stock_earnings_prelim(rcept_no,code,rcept_dt,report_nm,period,cons,sales,op,ni,ni_parent,sales_cum,op_cum,ni_cum,unit,parsed) values %s
          on conflict(rcept_no) do update set period=excluded.period,cons=excluded.cons,sales=excluded.sales,op=excluded.op,ni=excluded.ni,ni_parent=excluded.ni_parent,
            sales_cum=excluded.sales_cum,op_cum=excluded.op_cum,ni_cum=excluded.ni_cum,unit=excluded.unit,parsed=excluded.parsed,updated_at=now()""", out)
        log(f"저장 {len(out)}건")
    open("dart_prelim.md", "w", encoding="utf-8").write("\n".join(L))
