# -*- coding: utf-8 -*-
"""돈의 순환: 금리 → 자금 조달 → 금융기관 여력 → 신용 → 돈의 이동 → 자산 가격. 2026-12-22 bj 승인.
글로벌 시황 > 시장 사계 맨 위 카드의 자료를 받아 규칙으로 판정하고 liq_state에 하루 1행 저장. 매매·엔진과 무관, 주문 없음.

출처(모두 무료·키 없음): 연준 H.15(금리)·H.4.1(대차대조표) · 뉴욕 연은(SOFR·기준금리 목표·비상 대출 창구) · FRED(신용·달러·물가·고용) · Yahoo 주봉
  · 한국 금리는 이미 있는 season_base_rate · season_rate_weekly
구도 = 정책(실효 기준금리 10영업일 평균의 26주 변화 ±0.2%p: 인상/동결/인하) × 신용(BAA 회사채−10년물 5일 평균의 13주 변화 ±0.1%p: 벌어짐/비슷/좁아짐)
자산별 과거 성적은 data/liq_assets.json(이 파일의 --bt 로 다시 계산, 같은 구도 정의)
사용: python 440_liquidity.py [--dry] | --bt
자료가 빠지면: 구도에 꼭 필요한 것(DFF·BAA10Y)이 없으면 저장하지 않고 실패로 끝냄(화면은 지난 값과 그 날짜 유지). 나머지는 지난 값을 쓰고 이름을 남김."""
import os, sys, io, csv, re, json, time, zipfile, datetime
import xml.etree.ElementTree as ET
import numpy as np, pandas as pd, requests

UA = {"User-Agent": "Mozilla/5.0"}
CURL = {"User-Agent": "curl/8.5.0", "Accept": "*/*"}      # FRED는 브라우저 이름으로 부르면 응답하지 않음(2026-12-22 확인)
ASSET_FILE = "data/liq_assets.json"
REP = []
def log(m=""):
    print(m, flush=True); REP.append(str(m))

# ── 받기 ─────────────────────────────────────────────────────────
def ser(rows):
    s = pd.Series([float(b) for _, b in rows], index=pd.to_datetime([a for a, _ in rows])).sort_index()
    return s[~s.index.duplicated(keep="last")]

def tries(fn, n=3):
    for k in range(n):
        try: return fn()
        except Exception as e:
            err = e; time.sleep(3 * (k + 1))
    raise err

def fed_zip(rel, want):
    r = requests.get(f"https://www.federalreserve.gov/datadownload/Output.aspx?rel={rel}&filetype=zip", headers=UA, timeout=(10, 120)); r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content)); n = [x for x in z.namelist() if x.endswith("_data.xml")][0]; out = {}
    for _, e in ET.iterparse(z.open(n)):
        if not e.tag.endswith("}Series"): continue
        k = want.get(e.attrib.get("SERIES_NAME"))
        if k: out[k] = ser([(o.get("TIME_PERIOD"), o.get("OBS_VALUE")) for o in e if o.tag.endswith("Obs") and o.get("OBS_STATUS") == "A" and o.get("TIME_PERIOD") >= "1985"])
        e.clear()
    return out

def fred(k):
    r = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={k}", headers=CURL, timeout=(8, 30)); r.raise_for_status()
    return ser([x[:2] for x in list(csv.reader(io.StringIO(r.text)))[1:] if len(x) > 1 and x[1] not in ("", ".") and x[0] >= "1985"])

def nyfed():
    B = "https://markets.newyorkfed.org/api"; t = datetime.date.today(); out = {}
    g = lambda u: requests.get(B + u, headers=UA, timeout=(10, 60)).json()
    j = g(f"/rates/secured/sofr/search.json?startDate={t - datetime.timedelta(days=500)}&endDate={t}")["refRates"]
    out["SOFR"] = ser([(x["effectiveDate"], x["percentRate"]) for x in j if x.get("percentRate") is not None])
    j = g(f"/rates/unsecured/effr/search.json?startDate=2021-01-01&endDate={t}")["refRates"]
    out["TARU"] = ser([(x["effectiveDate"], x["targetRateTo"]) for x in j if x.get("targetRateTo")])
    j = g(f"/rp/results/search.json?startDate={t - datetime.timedelta(days=60)}&operationTypes=Repo")["repo"]["operations"]; d = {}
    for x in j: d[x["operationDate"]] = d.get(x["operationDate"], 0) + float(x.get("totalAmtAccepted") or 0) / 1e9
    out["REPO"] = ser(list(d.items()))
    return out

YH = {"SPX": "^GSPC", "NDX": "^NDX", "KOSPI": "^KS11", "GOLD": "GC=F", "GSCI": "^SPGSCI", "VUSTX": "VUSTX", "VWEHX": "VWEHX", "XLP": "XLP", "XLK": "XLK", "EEM": "EEM", "VIX": "^VIX"}
YBT = {"VFITX": "VFITX", "XLE": "XLE", "XLV": "XLV", "DXY": "DX-Y.NYB"}
def yahoo(sym):
    for h in ("query1", "query2"):
        r = requests.get(f"https://{h}.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(sym)}", headers=UA, timeout=30,
                         params={"period1": 473385600, "period2": int(time.time()), "interval": "1wk"})
        if r.status_code == 200: break
    r.raise_for_status(); j = r.json()["chart"]["result"][0]; q = j["indicators"]
    a = (q.get("adjclose") or [{}])[0].get("adjclose") or q["quote"][0]["close"]
    s = ser([(datetime.datetime.fromtimestamp(t + 43200, datetime.timezone.utc).date().isoformat(), v) for t, v in zip(j["timestamp"], a) if v])
    s.index = [d + pd.Timedelta(days=(4 - d.weekday()) % 7) for d in s.index]      # 그 주 금요일로
    return s[~s.index.duplicated(keep="last")]

FRED = "BAA10Y BAMLH0A0HYM2 DTWEXBGS VIXCLS NFCI IORB CPIAUCSL CPILFESL UNRATE ICSA TOTLL".split()
def fetch(bt=False):
    D, bad = {}, []
    def put(name, fn):
        try:
            r = tries(fn); D.update(r if isinstance(r, dict) else {name: r})
        except Exception as e: bad.append(name); log(f"- 받기 실패 {name}: {type(e).__name__} {str(e)[:90]}")
    put("H15", lambda: fed_zip("H15", {"RIFSPFF_N.B": "DFF", "RIFLGFCY02_N.B": "DGS2", "RIFLGFCY10_N.B": "DGS10", "RIFLGFCM03_N.B": "DGS3MO", "RIFLGFCY10_XII_N.B": "DFII10"}))
    if not bt:
        put("H41", lambda: fed_zip("H41", {"RESPPMA_N.WW": "WALCL", "RESPPLLDT_N.WW": "TGA", "RESPPLLR_N.WW": "RRP"}))
        put("NYFED", nyfed)
    for k in (["BAA10Y"] if bt else FRED): put(k, lambda k=k: fred(k))
    for k, s in ({**YH, **YBT} if bt else YH).items(): put("Y_" + k, lambda k=k, s=s: {"Y_" + k: yahoo(s)}); time.sleep(.3)
    return D, bad

# ── 구도(실시간·과거 검증이 같은 식) ─────────────────────────────────
def policy(x): return "인상" if x > .2 else "인하" if x < -.2 else "동결"
def credit(x): return "벌어짐" if x > .1 else "좁아짐" if x < -.1 else "비슷"
def ago(s, days): 
    s = s[:s.index[-1] - pd.Timedelta(days=days)]; return float(s.iloc[-1])
def changes(D):
    ff = D["DFF"].rolling(10, min_periods=5).mean().dropna(); b = D["BAA10Y"].rolling(5, min_periods=3).mean().dropna()
    return float(ff.iloc[-1]) - ago(ff, 182), float(b.iloc[-1]) - ago(b, 91)
def stage(p, c, crisis=False):
    if crisis: return 4
    if p == "인하": return 4 if c == "벌어짐" else 1
    if p == "동결": return 4 if c == "벌어짐" else 2
    return 3

# ── 과거 성적 ─────────────────────────────────────────────────────
ASSETS = [("CASH", "현금·초단기채(미국 3개월)", "현금·단기채"), ("VFITX", "미국 중기 국채", ""), ("VUSTX", "미국 장기 국채", ""), ("VWEHX", "하이일드 채권", ""), ("SPX", "미국 주식(S&P 500)", "미국 주식"),
          ("NDX", "나스닥 100", ""), ("XLE", "미국 에너지주", "에너지주"), ("XLP", "미국 필수소비재", "필수소비재"), ("XLV", "미국 헬스케어", "헬스케어"), ("KOSPI", "코스피", ""), ("EEM", "신흥국 주식", "신흥국"), ("DXY", "달러", ""), ("GOLD", "금", ""), ("GSCI", "원자재", "")]
def backtest(D, end=None):
    W = pd.date_range("1986-01-03", end or D["BAA10Y"].index[-1], freq="W-FRI")
    wk = lambda s: s.reindex(s.index.union(W)).ffill(limit=12).reindex(W)
    ff = wk(D["DFF"].rolling(10, min_periods=5).mean()); b = wk(D["BAA10Y"].rolling(5, min_periods=3).mean())
    dff, dc = ff - ff.shift(26), b - b.shift(13)
    S = pd.Series([f"{policy(x)}·{credit(y)}" if x == x and y == y else None for x, y in zip(dff, dc)], index=W)
    F = pd.DataFrame({k: (1 + wk(D["DGS3MO"]) / 5200).cumprod() if k == "CASH" else D["Y_" + k].reindex(W) for k, *_ in ASSETS})
    f = (F.shift(-26) / F - 1) * 100; H1 = np.array(W < "2006-01-01"); out = []
    for k, n, sh in ASSETS:
        x = f[k]; lo = pd.concat([F[k].shift(-i) for i in range(1, 27)], axis=1).min(axis=1) / F[k] - 1
        def st(m):
            m = np.array(m) & x.notna().values; z = x[m]
            r = lambda q: None if len(q) < 8 else round(float(q.median()), 1)
            return dict(med=r(z), up=round(float((z > 0).mean()) * 100) if len(z) else None, dd=round(float((lo[m] < -.1).mean()) * 100) if len(z) else None, h1=r(x[m & H1]), h2=r(x[m & ~H1]), n=int(m.sum()))
        a = st(np.ones(len(W), bool)); by = {}
        for s in sorted(set(S.dropna())):
            z = st(S == s); d = None if z["med"] is None else z["med"] - a["med"]; hs = [(z[h], a[h]) for h in ("h1", "h2")]
            ok = lambda sg: all(q is not None and (q - w) * sg > 0 for q, w in hs)
            z["l"] = "" if d is None else "유리" if d > .5 and ok(1) else "불리" if d < -.5 and ok(-1) else "비슷"; by[s] = z
        out.append(dict(k=k, n=n, s=sh or n, all=a, by=by))
    ep = {}
    for s in sorted(set(S.dropna())):
        ix = pd.Series(W[np.array(S == s)]); ep[s] = int((ix.diff() > pd.Timedelta(days=91)).sum() + 1)
    return dict(made=str(datetime.date.today()), span=f"{W[0]:%Y}~{W[-1]:%Y-%m}", episodes=ep, assets=out)

# ── 판정과 문구 ───────────────────────────────────────────────────
def pm(x, d=1): return ("+" if round(x, d) > 0 else "−" if round(x, d) < 0 else "") + f"{abs(x):.{d}f}"
def spark(s):
    s = s.dropna(); s = s[s.index >= s.index[-1] - pd.Timedelta(days=370)].resample("W-FRI").last().ffill(); return [round(float(x), 3) for x in s]
def yoy(s):
    o = {}
    for t in s.index[-14:]:
        p = t - pd.DateOffset(years=1)
        if p in s.index: o[t] = (s[t] / s[p] - 1) * 100
    return pd.Series(o)

def values(D, kr):
    """화면에 쓰는 수치. 자료가 없는 묶음은 건너뜀(부르는 쪽에서 지난 값으로 채움)."""
    v, sp, miss = {}, {}, []
    def part(name, fn):
        try: fn()
        except Exception as e: miss.append(name); log(f"- 계산 건너뜀 {name}: {type(e).__name__} {str(e)[:80]}")
    v["dff"], v["dbaa"] = (round(x, 3) for x in changes(D))
    ch = lambda k, n: (float(D["Y_" + k].iloc[-1] / D["Y_" + k].iloc[-1 - n]) - 1) * 100
    hi = lambda k: (float(D["Y_" + k].iloc[-1] / D["Y_" + k].iloc[-53:].max()) - 1) * 100
    def rates():
        v.update(y2=float(D["DGS2"].iloc[-1]), y2gap=float(D["DGS2"].iloc[-1] - D["DFF"].iloc[-1]), curve=float(D["DGS10"].iloc[-1] - D["DGS2"].iloc[-1]), real=float(D["DFII10"].iloc[-1]), realp=float((D["DFII10"] > D["DFII10"].iloc[-1]).mean() * 100)); sp["y2"] = spark(D["DGS2"])
    def target():
        t = D["TARU"]; c = t.diff(); v["ff"] = float(t.iloc[-1]); mv = c[c != 0].dropna(); n, sg = 0, np.sign(mv.iloc[-1])
        for x in mv.iloc[::-1]:
            if np.sign(x) != sg: break
            n += 1
        v.update(ffn=int(n * sg), ff0=str(mv.index[-n].date()))
    def fund():
        x = ((D["SOFR"] - D["IORB"].reindex(D["SOFR"].index.union(D["IORB"].index)).ffill().reindex(D["SOFR"].index)) * 100).dropna().rolling(20).mean().dropna(); v["sofr"] = float(x.iloc[-1]); sp["sofr"] = spark(x)
    def usd(): v["usd13"] = (float(D["DTWEXBGS"].iloc[-1]) / ago(D["DTWEXBGS"], 91) - 1) * 100
    def bal(): 
        n = (D["WALCL"] - D["TGA"] - D["RRP"]).dropna() / 1e6; v.update(nl=float(n.iloc[-1]), nl13=(float(n.iloc[-1]) - ago(n, 91)) * 1000); sp["nl"] = spark(n)
    def repo():
        r = D["REPO"]; r = r[r.index >= r.index[-1] - pd.Timedelta(days=30)]; v.update(repo=float(r.max()), repod=str(r.idxmax().date()))
    def baa(): v.update(baa=float(D["BAA10Y"].iloc[-1]), baap=float((D["BAA10Y"] <= D["BAA10Y"].iloc[-1]).mean() * 100))
    def hy():
        h = D["BAMLH0A0HYM2"]; y = h[h.index >= h.index[-1] - pd.Timedelta(days=365)]; v.update(hy=float(h.iloc[-1]), hylo=float(y.min()), hylod=str(y.idxmin().date()), hyhi=float(y.max())); sp["hy"] = spark(h)
    def loan(): v["loan"] = (float(D["TOTLL"].iloc[-1]) / ago(D["TOTLL"], 364) - 1) * 100
    def move(): v.update(xlp=ch("XLP", 13), xlk=ch("XLK", 13), eem=ch("EEM", 13)); v["def13"] = v["xlp"] - v["xlk"]; sp["def"] = spark((D["Y_XLP"] / D["Y_XLK"]) * 100)
    def price(): v.update({k.lower(): hi(k) for k in ("SPX", "NDX", "KOSPI", "GOLD")}); sp["spx"] = spark(D["Y_SPX"])
    def vix(): v.update(vix=float(D["VIXCLS"].iloc[-1]))
    def nfci(): v.update(nfci=float(D["NFCI"].iloc[-1]))
    def cpi():
        c, k = yoy(D["CPIAUCSL"]), yoy(D["CPILFESL"]); p = k[:k.index[-1] - pd.DateOffset(months=3)]
        v.update(cpi=float(c.iloc[-1]), core=float(k.iloc[-1]), core3=float(p.iloc[-1]), cpim=f"{c.index[-1].month}월", corem=f"{p.index[-1].month}월")
    def job():
        u, i = D["UNRATE"], D["ICSA"].rolling(4).mean().dropna(); v.update(un=float(u.iloc[-1]), un6=float(u.iloc[-1] - u.iloc[-7]), ic=float(i.iloc[-1]) / 1e4, ic26=(float(i.iloc[-1]) / ago(i, 182) - 1) * 100)
    def corr():
        c = pd.DataFrame({k: D["Y_" + k] for k in ("SPX", "VUSTX", "GOLD", "GSCI", "VWEHX")}).dropna().pct_change().iloc[-13:].corr().values; v["corr"] = float(c[np.triu_indices(5, 1)].mean())
    def cmp22():
        if policy(v["dff"]) != "인상" or v.get("ffn", 0) <= 0: return
        t0 = pd.Timestamp(v["ff0"]); n = int((D["Y_NDX"].index[-1] - t0).days // 7)
        if not 4 <= n <= 60: return
        def r(k, t):
            s = D["Y_" + k]; return round((float(s[:t + pd.Timedelta(weeks=n)].iloc[-1]) / float(s[:t].iloc[-1]) - 1) * 100, 1)
        v["cmp"] = dict(n=n, a={k: r(k, pd.Timestamp("2022-03-16")) for k in ("NDX", "VUSTX", "KOSPI")}, b={k: r(k, t0) for k in ("NDX", "VUSTX", "KOSPI")})
    for n, fn in list(locals().items()):
        if n in ("rates", "target", "fund", "usd", "bal", "repo", "baa", "hy", "loan", "move", "price", "vix", "nfci", "cpi", "job", "corr", "cmp22"): part(n, fn)
    v.update(kr)
    return {k: (round(x, 3) if isinstance(x, float) else x) for k, x in v.items()}, sp, miss

def eok(b): return f"{round(abs(b) * 10):,}억 달러"        # 10억 달러 단위 → 억 달러

def judge(asof, v, sp, A):
    P, C = policy(v["dff"]), credit(v["dbaa"]); st = f"{P}·{C}"; T, E, N = "t", "e", ""
    bad = [["하이일드 추가 금리 5%p 넘음", v["hy"] > 5, f"{v['hy']:.2f}"], ["시카고 연은 금융여건지수 0 넘음", v["nfci"] > 0, pm(v["nfci"], 2)], ["VIX 30 넘음", v["vix"] > 30, f"{v['vix']:.0f}"]]
    nb = sum(x[1] for x in bad); sg = stage(P, C, nb >= 2)
    up = [["회사채 추가 금리가 13주 전보다 0.1%p 넘게 좁아짐", v["dbaa"] < -.1, pm(v["dbaa"], 2) + "%p"], ["시장이 연준 인상은 끝났다고 봄 (2년물이 실효 기준금리 아래)", v["y2gap"] <= 0, pm(v["y2gap"], 2) + "%p"],
          ["달러가 13주 전보다 약해짐", v["usd13"] < 0, pm(v["usd13"]) + "%"], ["하루짜리 달러 금리가 연준 기준 아래로", v["sofr"] <= 0, pm(v["sofr"]) + "bp"]]
    if v.get("kr26") is not None: up.append(["한국 10년 국채 금리가 26주 전보다 0.1%p 넘게 내림", v["kr26"] < -.1, pm(v["kr26"], 2) + "%p"])
    head = {"인상·벌어짐": "금리 인상이 신용까지 번지기 시작한 구간", "인상·비슷": "금리는 오르지만 신용은 아직 버티는 구간", "인상·좁아짐": "금리가 올라도 돈은 위험을 지는 구간",
            "동결·벌어짐": "금리는 멈췄는데 신용이 나빠지는 구간", "동결·비슷": "금리와 신용이 모두 잠잠한 구간", "동결·좁아짐": "신용이 넓어지며 이익이 자라는 구간",
            "인하·벌어짐": "금리를 내려도 신용이 나빠지는 구간", "인하·비슷": "금리 인하가 신용으로 옮겨 가기를 기다리는 구간", "인하·좁아짐": "금리 인하가 신용까지 풀리게 한 구간"}[st]
    tail = {0: "위기는 아직 아닙니다" if C == "벌어짐" else "", 1: "위기 신호가 하나 켜졌습니다"}.get(nb, "위기로 번지는 중입니다")
    kb = v.get("kr_b26") or 0; kp = "인상" if kb > 0 else "인하" if kb < 0 else "동결"
    w = {"인상": "올리는", "인하": "내리는", "동결": "그대로 두는"}
    l1 = f"연준과 한국은행이 함께 금리를 {w[P]} 중입니다." if kp == P else f"연준은 금리를 {w[P]} 중이고, 한국은행은 {w[kp]} 중입니다."
    l2 = f"미국 회사채 추가 금리는 13주 동안 {abs(v['dbaa']):.2f}%p {'벌어졌고' if v['dbaa'] > 0 else '좁아졌고'}, 달러는 {abs(v['usd13']):.1f}% {'올랐습니다' if v['usd13'] > 0 else '내렸습니다'}."
    l3 = f"은행 대출은 1년 전보다 {abs(v['loan']):.1f}% {'늘었고' if v['loan'] > 0 else '줄었고'} VIX는 {v['vix']:.0f}입니다."
    # 자산
    nx = "인하·좁아짐"; R = []
    for a in A["assets"]:
        z = lambda q: {k: q.get(k) for k in ("med", "up", "dd", "l")}; R.append(dict(k=a["k"], n=a["n"], all=a["all"]["med"], now=z(a["by"][st]), nx=z(a["by"][nx]), s=a["s"]))
    top = lambda key, l, sg_: [r["s"] for r in sorted([r for r in R if r[key]["l"] == l], key=lambda r: -sg_ * (r[key]["med"] - r["all"]))][:3]
    kn = next(r for r in R if r["k"] == "KOSPI"); jn = lambda L: ", ".join(L) or "뚜렷한 쪽 없음"
    box = [["이 구도에서 나았던 쪽", jn(top("now", "유리", 1)), "1986년 이후 같은 구도 뒤 26주, 평소와 비교"],
           ["이 구도에서 나빴던 쪽", jn(top("now", "불리", -1)), f"코스피는 26주 안에 10% 넘게 빠진 때가 {kn['now']['dd']}%"],
           ["구도가 바뀌면 먼저 볼 쪽", jn(top("nx", "유리", 1)), f"인하와 신용 완화가 겹친 뒤 코스피 중간값 {pm(kn['nx']['med'])}%"] if st != nx else ["이 구도의 코스피", f"26주 중간값 {pm(kn['nx']['med'])}%", f"오른 때 {kn['nx']['up']}%"]]
    # 6단계
    t1 = ("조임", T) if P == "인상" else ("풀림", E) if P == "인하" else ("보통", N)
    t2 = ("조임", T) if v["sofr"] > 3 or v["usd13"] > 3 else ("풀림", E) if v["sofr"] <= 0 and v["usd13"] < 0 else ("보통", N)
    t3 = ("조임", T) if v["nl13"] < -150 else ("주의", T) if v["repo"] > 10 else ("풀림", E) if v["nl13"] > 150 else ("보통", N)
    t4 = ("조임", T) if C == "벌어짐" else ("풀림", E) if C == "좁아짐" else ("보통", N)
    t5 = ("방어로 이동", T) if v["def13"] > 5 else ("위험 자산으로", E) if v["def13"] < -5 else ("보통", N)
    t6 = ("크게 내림", T) if v["spx"] < -10 else ("내림", N) if v["spx"] < -3 else ("고점 부근", N)
    n = abs(v["ffn"]); y, m = v["ff0"][:4], int(v["ff0"][5:7]); rd = v["repod"]
    more = f"2년물(선) {v['y2']:.2f}%라 시장은 {'더 올릴 것으로 봅니다' if v['y2gap'] > .1 else '내릴 것으로 봅니다' if v['y2gap'] < -.1 else '지금 수준이 이어질 것으로 봅니다'}"
    steps = [["1 중앙은행", *t1, f"{v['ff']:.2f}%", sp.get("y2"), f"연준 상단 금리, {y}년 {m}월부터 {n}번 {'인상' if v['ffn'] > 0 else '인하'}. {more}"],
             ["2 자금 조달", *t2, pm(v["sofr"]) + "bp", sp.get("sofr"), f"하루짜리 달러 금리와 연준 기준의 차이(20일 평균). 달러 13주 {pm(v['usd13'])}%"],
             ["3 금융기관 여력", *t3, f"{v['nl']:.2f}조 달러", sp.get("nl"), f"시장에 남은 돈. 13주 {'+' if v['nl13'] > 0 else '−'}{eok(v['nl13'])}. " + (f"{int(rd[5:7])}월 {int(rd[8:])}일 연준 비상 창구에서 하루 {eok(v['repo'])}를 빌려 씀" if v["repo"] > 1 else "최근 30일 연준 비상 창구는 거의 쓰지 않음")],
             ["4 신용", *t4, f"{v['hy']:.2f}%p", sp.get("hy"), f"부실 위험 회사채의 추가 금리. 1년 최저 {v['hylo']:.2f}({int(v['hylod'][5:7])}월), 최고 {v['hyhi']:.2f}. 은행 대출 1년 {pm(v['loan'])}%"],
             ["5 돈이 가는 곳", *t5, pm(v["def13"], 0) + "%p", sp.get("def"), f"13주 필수소비재 {pm(v['xlp'])}%, 기술주 {pm(v['xlk'])}%, 신흥국 {pm(v['eem'])}%"],
             ["6 자산 가격", *t6, pm(v["spx"]) + "%", sp.get("spx"), f"S&P 1년 고점 대비. 나스닥 100 {pm(v['ndx'])}%, 코스피 {pm(v['kospi'])}%, 금 {pm(v['gold'])}%"]]
    # 다섯 가지 힘
    money = "거의 그대로" if abs(v["nl13"]) < 150 else "늘고" if v["nl13"] > 0 else "줄고"
    cost = "빌리는 값이 오름" if t2[0] == "조임" else "빌리는 값이 내림" if t2[0] == "풀림" else "빌리는 값은 보통"
    f1 = t2 if t2[0] != "보통" else t3
    f2 = ("높음", T) if v["realp"] < 20 else ("낮음", E) if v["realp"] > 80 else ("보통", N)
    dcr = v["core"] - v["core3"]; f3 = ("다시 오름", T) if dcr > .15 else ("내려감", E) if dcr < -.15 else ("그대로", N)
    f4 = ("약해짐", T) if v["un6"] >= .3 or v["ic26"] > 15 else ("강함", E) if v["un6"] <= 0 and v["ic26"] <= 0 else ("보통", N)
    f5 = ("위축", T) if v["vix"] > 25 or v["corr"] > .35 else ("강함", E) if v["vix"] < 14 else ("보통", N)
    fr = f"상위 {max(1, round(v['realp']))}%" if v["realp"] <= 50 else f"하위 {max(1, round(100 - v['realp']))}%"
    stop = " 연준이 멈출 이유가 적음" if P == "인상" and f4[0] == "강함" and dcr > -.15 else ""
    five = [["유동성", "돈이 늘고 있나, 줄고 있나", *f1, f"시장에 남은 돈은 {money}{'인데' if money == '거의 그대로' else ' 있고'} {cost}", "모든 시장"],
            ["금리", "돈의 값은 얼마인가", *f2, f"물가를 뺀 10년 금리 {v['real']:.2f}%, 2003년 이후 {fr}. 장단기 차이는 {pm(v['curve'], 2)}%p", "채권, 성장주, 금"],
            ["물가", "돈의 구매력은 어떤가", *f3, f"{v['cpim']} {v['cpi']:.1f}%. 식품·에너지를 빼면 {v['corem']} {v['core3']:.1f}%에서 {v['core']:.1f}%로", "원자재, 채권"],
            ["성장", "이익이 좋아지고 있나", *f4, f"실업률 {v['un']:.1f}%, 새 실업수당 신청 주 {v['ic']:.1f}만 건(26주 {pm(v['ic26'], 0)}%).{stop}", "주식, 회사채"],
            ["위험 선호", "위험을 지려 하나, 피하나", *f5, f"VIX {v['vix']:.0f}. 자산끼리 함께 움직이는 정도 {v['corr']:.2f}, " + ("한꺼번에 팔리는 모습" if v["corr"] > .35 else "한꺼번에 팔리는 모습은 없음"), "외환, 주식, 회사채"]]
    thin = "위험을 지는 대가가 아직 얇아 더 벌어질 여지가 있습니다" if v["baap"] < 33 else "위험을 지는 대가가 이미 두꺼워 나쁜 소식이 꽤 반영됐습니다" if v["baap"] > 67 else "과거 중간 수준입니다"
    side = [["가격에 얼마나 반영됐나", f"회사채 추가 금리는 {v['baa']:.2f}%p로, 1986년 이후 하위 {max(1, round(v['baap']))}%입니다. {thin}."]]
    if v.get("cmp") and P == "인상":
        c = v["cmp"]; g = lambda k: f"그때 {pm(c['a'][k])}%, 이번 {pm(c['b'][k])}%"
        side.append([f"2022년 인상 때와 비교 (첫 인상 뒤 {c['n']}주)", f"나스닥 100은 {g('NDX')}. 미국 장기 국채는 {g('VUSTX')}. 코스피는 {g('KOSPI')}."])
    why = "지금은 신용이 벌어지는 중이라, 돈이 늘더라도 급한 불을 끄는 쪽에 가깝습니다." if C == "벌어짐" else "지금은 신용이 좁아지는 중이라, 돈이 는다면 건강한 증가에 가깝습니다." if C == "좁아짐" else "지금은 신용이 어느 쪽으로도 움직이지 않습니다."
    late = " 후반" if st == "인상·벌어짐" and sg == 3 else ""
    return dict(asof=asof, state=st, stage=sg, late=late.strip(), head=head, tail=tail, lead=" ".join((l1, l2, l3)), box=box, five=five, side=side, steps=steps, assets=R, up=up, bad=bad, why=why,
                now=f"{P} + 신용 {C}", ep=A["episodes"].get(st), span=A["span"])

# ── 저장 ─────────────────────────────────────────────────────────
def main():
    if "--bt" in sys.argv:
        D, bad = fetch(bt=True)
        if bad: sys.exit("받지 못한 자료가 있어 과거 성적을 다시 만들지 않음: " + ", ".join(bad))
        open(ASSET_FILE, "w", encoding="utf-8").write(json.dumps(backtest(D), ensure_ascii=False, separators=(",", ":"))); log("과거 성적 다시 계산함"); return
    import psycopg2
    dry = "--dry" in sys.argv; con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor()
    D, bad = fetch()
    if "DFF" not in D or "BAA10Y" not in D: sys.exit("금리 또는 신용 자료를 받지 못해 저장하지 않음")
    asof = str(min(D["DFF"].index[-1], D["BAA10Y"].index[-1]).date())
    kr = {}
    cur.execute("select rate, (select rate from season_base_rate where eff_date <= current_date - 182 order by eff_date desc limit 1) from season_base_rate order by eff_date desc limit 1"); r = cur.fetchone()
    if r and r[1] is not None: kr.update(bok=float(r[0]), kr_b26=round(float(r[0] - r[1]), 2))
    cur.execute("select kr10 from season_rate_weekly where kr10 is not null order by week desc limit 27"); r = cur.fetchall()
    if len(r) == 27: kr.update(kr10=float(r[0][0]), kr26=round(float(r[0][0] - r[26][0]), 3))
    v, sp, miss = values(D, kr)
    cur.execute("select to_regclass('public.liq_state')"); old = None
    if cur.fetchone()[0]:
        cur.execute("select v from liq_state order by d desc limit 1"); old = cur.fetchone()
    if old:      # 못 받은 수치는 지난 값으로(비교 문구는 새로 계산된 것만)
        for k, x in old[0].items():
            if k not in v and k not in ("cmp", "sp"): v[k] = x
        for k, x in (old[0].get("sp") or {}).items(): sp.setdefault(k, x)
    p = judge(asof, v, sp, json.load(open(ASSET_FILE, encoding="utf-8"))); p["miss"] = miss
    log(f"# 돈의 순환 {asof}\n- 구도 {p['state']} · 단계 {p['stage']} · {p['head']} · {p['tail']}\n- 못 받은 것: {', '.join(bad + miss) or '없음'}\n- 켜진 신호: 풀림 {sum(x[1] for x in p['up'])}/{len(p['up'])} · 위기 {sum(x[1] for x in p['bad'])}/3")
    for s in p["steps"]: log(f"- {s[0]} [{s[1]}] {s[3]} — {s[5]}")
    for s in p["five"]: log(f"- {s[0]} [{s[2]}] {s[4]}")
    if dry: log("(시험 실행 — 저장하지 않음)")
    else:
        J = lambda x: json.dumps(x, ensure_ascii=False)
        cur.execute("""insert into liq_state(d,state,stage,v,payload,updated_at) values(%s,%s,%s,%s,%s,now())
          on conflict(d) do update set state=excluded.state,stage=excluded.stage,v=excluded.v,payload=excluded.payload,updated_at=now()""", (asof, p["state"], p["stage"], J({**v, "sp": sp}), J(p)))
        cur.execute("update liq_state set payload=null, v=v-'sp' where d<(select max(d) from liq_state) and payload is not null"); con.commit(); log("- 저장 완료")
    open("liquidity_report.md", "w", encoding="utf-8").write("\n".join(REP) + "\n")

if __name__ == "__main__":
    main()
