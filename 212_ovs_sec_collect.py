# -*- coding: utf-8 -*-
"""미국 종목(us_master NAS·NYS·AMS, ETF 제외) 확정 실적을 미국 SEC 공시(XBRL companyfacts, us-gaap)에서 받아 ovs_earnings 에 채움 — 2026-12-17.
네이버 해외 재무(211)에 없는 EPS·BPS·ROE·영업현금흐름·설비투자와 더 긴 과거(2022 회계연도~)를 채우고,
매출·영업이익·순이익은 SEC(GAAP) 값이 있으면 그것을 씀(네이버 수집이 덮어쓰지 않음).
- 4분기는 공시에 따로 없어 '연간 − 3분기 누적'으로 계산(EPS도 같은 방식이라 근사값). 현금흐름은 누적값 차이로 분기 값 계산.
- BPS = 기말 자기자본 ÷ 발행주식수(표지 기준, 가장 가까운 날짜) · ROE = 순이익(분기는 ×4) ÷ 평균 자기자본.
- 외국 회사(20-F·40-F, IFRS)는 us-gaap 항목이 없어 건너뜀 → 네이버 자료만.
규칙: SEC 공정 이용(초당 10회 이하, User-Agent 에 연락처). 연락처는 GitHub 비밀값 SEC_UA_EMAIL(코드에 적지 않음). 없으면 아무것도 안 하고 끝냄.
사용법: python 212_ovs_sec_collect.py [--all] [종목코드,쉼표]
  기본  : 최근 4일 SEC 일일 제출 목록에서 10-Q·10-K 를 낸 등록 종목 + 아직 SEC 행이 없는 종목만
  --all : 미국 등록 종목 전부
결과: ovs_sec.md"""
import os, sys, re, time, json, datetime, requests, psycopg2
from psycopg2.extras import execute_values
EMAIL = os.environ.get("SEC_UA_EMAIL", "").strip()
ALL = "--all" in sys.argv
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ONLY = [x for x in (ARGS[0] if ARGS else "").replace(" ", "").split(",") if x]
FROM_FY_END = datetime.date(2022, 1, 1)   # 이 날짜 이후에 끝나는 기간만 저장
L = []
def log(m=""): print(m, flush=True); L.append(str(m))
def done():
    open("ovs_sec.md", "w", encoding="utf-8").write("\n".join(L)); sys.exit(0)
log(f"# 미국 종목 SEC 실적 수집 {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())} · {'전체' if ALL else '새 공시만'}")
if not EMAIL:
    log("SEC_UA_EMAIL 비밀값이 없어 건너뜀(SEC 공정 이용 규칙상 연락처 필요)."); done()
H = {"User-Agent": f"stock-radar-data {EMAIL}", "Accept-Encoding": "gzip, deflate"}
_last = [0.0]
def sec(url, js=True):
    for k in range(4):
        w = 0.15 - (time.time() - _last[0])
        if w > 0: time.sleep(w)
        _last[0] = time.time()
        try:
            r = requests.get(url, headers=H, timeout=60)
            if r.status_code == 200: return r.json() if js else r.text
            if r.status_code == 404: return None
            time.sleep(5 * (k + 1))   # 403·429 = 너무 잦음 → 늦춰 재시도
        except Exception: time.sleep(3)
    return None

# ── 대상 종목·CIK ──
c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.autocommit = True; cur = c.cursor()
cur.execute("select code from us_master where not is_etf and kis_excd in ('NAS','NYS','AMS') order by code")
ST = [r[0] for r in cur.fetchall() if not ONLY or r[0] in ONLY]
tk = sec("https://www.sec.gov/files/company_tickers.json") or {}
CIK = {}
for v in tk.values():
    CIK.setdefault(str(v.get("ticker", "")).upper(), int(v.get("cik_str")))
def cik_of(code):
    for t in (code, code.replace(".", "-"), code.replace(".", "")):
        if t.upper() in CIK: return CIK[t.upper()]
    return None
cur.execute("select distinct code from ovs_earnings where src like '%%sec%%'")
HAVE = {r[0] for r in cur.fetchall()}
NEW = set()
if not ALL and not ONLY:   # 최근 4일(주말 포함) 일일 제출 목록에서 10-Q·10-K 낸 CIK
    for d in range(4):
        day = datetime.date.today() - datetime.timedelta(days=d)
        txt = sec(f"https://www.sec.gov/Archives/edgar/daily-index/{day.year}/QTR{(day.month - 1) // 3 + 1}/form.{day:%Y%m%d}.idx", js=False) or ""
        for ln in txt.splitlines():
            m = re.match(r"^(10-Q|10-K|10-QT|10-KT)(/A)?\s+.*?\s(\d{1,10})\s+\d{8}\s+edgar/", ln)
            if m: NEW.add(int(m[3]))
TODO = [(cd, cik_of(cd)) for cd in ST]
miss = [cd for cd, k in TODO if not k]
TODO = [(cd, k) for cd, k in TODO if k and (ALL or ONLY or cd not in HAVE or k in NEW)]
log(f"미국 등록 {len(ST)} · CIK 없음 {len(miss)} · 이번 대상 {len(TODO)}" + (f" · 최근 제출 CIK {len(NEW)}" if NEW else ""))

# ── companyfacts → 기간별 값 ──
TAGS = {"sales": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet", "RevenuesNetOfInterestExpense"],
        "op_profit": ["OperatingIncomeLoss"],
        "net_income": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
        "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"],
        "ocf": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
        "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]}
EQ = ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]
def D(s): return datetime.date.fromisoformat(s)
def pmonth(e):   # 52·53주 회계연도: 달 초(1~7일)에 끝나면 앞 달로(네이버 기간과 맞춤)
    if e.day <= 7: e = e.replace(day=1) - datetime.timedelta(days=1)
    return f"{e.year}{e.month:02d}"
def series(gaap, tag, unit):
    """(start,end) → 가장 늦게 제출된 값"""
    out = {}
    for x in ((gaap.get(tag) or {}).get("units") or {}).get(unit) or []:
        if "start" not in x or "end" not in x or x.get("val") is None: continue
        k = (D(x["start"]), D(x["end"]))
        if k not in out or x.get("filed", "") >= out[k][1]: out[k] = (float(x["val"]), x.get("filed", ""))
    return {k: v[0] for k, v in out.items()}
def pick(gaap, field, unit):
    """후보 태그 중 최근 기간까지 값이 있는 태그 하나"""
    best, bend = {}, None
    for t in TAGS[field]:
        s = series(gaap, t, unit)
        if not s: continue
        e = max(k[1] for k in s)
        if bend is None or e > bend: best, bend = s, e
    return best
def periods(s, ann_ends, derive=True):
    """기간 값 → {('A',end):v, ('Q',end):v}. 분기 = 3개월 값, 없으면 누적값 차이(4분기 = 연간 − 3분기 누적)"""
    out = {}
    byend = {}
    for (st, en), v in s.items():
        days = (en - st).days
        if 350 <= days <= 380: out[("A", en)] = v
        if 80 <= days <= 100: out[("Q", en)] = v
        byend.setdefault(en, []).append((st, days, v))
    if not derive: return out   # 주당순이익은 누적값 차이로 못 구함(주식 수가 다름)
    ytd = {(st, en): v for (st, en), v in s.items()}
    for en, lst in byend.items():
        if ("Q", en) in out: continue
        for st, days, v in sorted(lst, key=lambda x: x[1]):
            if days < 170: continue
            prev = [(e2, v2) for (s2, e2), v2 in ytd.items() if s2 == st and 60 <= (en - e2).days <= 120]
            if prev:
                out[("Q", en)] = v - max(prev)[1]; break
    return out

SQL_COLS = ("sales", "op_profit", "net_income", "eps", "bps", "roe", "ocf", "capex")
SQL = ("insert into ovs_earnings (code,freq,period,end_date,ccy," + ",".join(SQL_COLS) + ",is_est,src,updated_at) values %s "
       "on conflict (code,freq,period) do update set end_date=coalesce(ovs_earnings.end_date, excluded.end_date), ccy=coalesce(ovs_earnings.ccy, excluded.ccy), "
       + ", ".join(f"{f}=coalesce(excluded.{f}, ovs_earnings.{f})" if f in ("sales", "op_profit", "net_income") else f"{f}=excluded.{f}" for f in SQL_COLS) +
       ", updated_at=now(), src=case when ovs_earnings.src is null or ovs_earnings.src='sec' then 'sec' when ovs_earnings.src like '%%sec%%' then ovs_earnings.src else ovs_earnings.src||'+sec' end")
ok = rows_n = 0; skip = []; t0 = time.time()
for code, cik in TODO:
    j = sec(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
    gaap = (j or {}).get("facts", {}).get("us-gaap") or {}
    if not gaap: skip.append(code); continue
    P = {}   # (freq,end) → dict
    for f in TAGS:
        unit = "USD/shares" if f == "eps" else "USD"
        for k, v in periods(pick(gaap, f, unit), None, derive=(f != "eps")).items():
            P.setdefault(k, {})[f] = v
    # 자기자본(시점 값)·발행주식수
    eq = {}
    for t in EQ:
        for x in ((gaap.get(t) or {}).get("units") or {}).get("USD") or []:
            if "start" in x: continue
            e = D(x["end"])
            if e not in eq or x.get("filed", "") >= eq[e][1]: eq[e] = (float(x["val"]), x.get("filed", ""))
        if eq: break
    # 4분기처럼 3개월 EPS가 없으면 같은 기간 연간 EPS/순이익 비율(가중 주식 수)로 계산
    for (fq, en), d in P.items():
        if fq == "Q" and d.get("eps") is None and d.get("net_income") is not None:
            a = P.get(("A", en)) or {}
            if a.get("eps") and a.get("net_income"):
                d["eps"] = d["net_income"] * a["eps"] / a["net_income"]
    # 발행주식수: 표지의 주식 수, 보통주가 여러 종류면 같은 제출서류의 값을 합함
    byk = {}
    dei = (j.get("facts", {}).get("dei") or {}).get("EntityCommonStockSharesOutstanding") or {}
    for x in (dei.get("units") or {}).get("shares") or []:
        k = (D(x["end"]), x.get("accn", ""))
        byk[k] = byk.get(k, 0.0) + float(x["val"])
    last = {}
    for (e, accn), v in byk.items():
        if e not in last or accn > last[e][0]: last[e] = (accn, v)
    sh = sorted((e, v[1]) for e, v in last.items())
    wsh = {}   # 표지 주식 수가 없으면(구글 등 여러 종류 보통주) 기간 가중평균 주식 수로
    for t in ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfSharesOutstandingBasic"):
        for (st, en), v in series(gaap, t, "shares").items():
            if 80 <= (en - st).days <= 380: wsh.setdefault(en, v)
    def shares_at(e):
        c_ = [s for s in sh if abs((s[0] - e).days) <= 120]
        return min(c_, key=lambda s: abs((s[0] - e).days))[1] if c_ else wsh.get(e)
    vals = []
    for (fq, en), d in sorted(P.items(), key=lambda x: x[0][1]):
        if en < FROM_FY_END: continue
        if not any(d.get(f) is not None for f in ("sales", "op_profit", "net_income", "eps")): continue
        e_now = eq.get(en, (None,))[0]
        prev_end = [e for e in eq if 60 <= (en - e).days <= (400 if fq == "A" else 120)]
        e_prev = eq[max(prev_end)][0] if prev_end else None
        n_sh = shares_at(en)
        bps = e_now / n_sh if e_now and n_sh else None
        avg = (e_now + e_prev) / 2 if e_now and e_prev else e_now
        ni = d.get("net_income")
        roe = ni * (1 if fq == "A" else 4) / avg * 100 if ni is not None and avg and avg > 0 else None
        sc = lambda v: None if v is None else v / 1e6   # 금액은 백만 달러(네이버와 같은 단위)
        vals.append((code, fq, pmonth(en), en, "USD", sc(d.get("sales")), sc(d.get("op_profit")), sc(ni), None if d.get("eps") is None else round(d["eps"], 4), None if bps is None else round(bps, 2),
                     None if roe is None else round(roe, 2), sc(d.get("ocf")), sc(d.get("capex")), False, "sec", datetime.datetime.utcnow()))
    uq = {}   # 같은 (주기, 달) 이 둘이면 나중에 끝나는 기간만
    for v in vals:
        if (v[1], v[2]) not in uq or v[3] > uq[(v[1], v[2])][3]: uq[(v[1], v[2])] = v
    vals = list(uq.values())
    if not vals: skip.append(code); continue
    try: execute_values(cur, SQL, vals)
    except Exception as e: skip.append(f"{code}(저장 오류 {type(e).__name__})"); continue
    ok += 1; rows_n += len(vals)
log(f"저장 {ok}종목 · {rows_n}행 · us-gaap 자료 없음 {len(skip)} · {int(time.time() - t0)}초")
if skip: log("SEC us-gaap 없음(외국 회사 20-F 등): " + ", ".join(skip))
if miss: log("SEC 종목코드 못 찾음: " + ", ".join(miss))
cur.execute("select count(*), count(distinct code) filter (where src like '%%sec%%'), pg_size_pretty(pg_total_relation_size('ovs_earnings')) from ovs_earnings")
n, ns, sz = cur.fetchone(); log(f"표 전체 {n}행 · SEC 반영 {ns}종목 · {sz}")
done()
