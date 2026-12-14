#!/usr/bin/env python3
"""시장 사계(우라가미)·코스톨라니 달걀 판정에 쓸 자료 수집 — 2026-12-14 bj 승인(1단계: 수집 표와 과거 채우기).

표(425_seasons.sql): season_rate_weekly(주간 국고채 10년·기준금리) · season_base_rate(기준금리 결정 이력)
  · season_macro_monthly(월간 수출) · season_earnings_q(분기 상장사 영업이익 합계) · season_money_daily(일별 거래대금·예탁금·신용)
  · season_log(주간 판정, 2단계에서 채움)
출처: 국고채 10년 = 네이버 일별(약 3~4년) + 그 앞은 FRED 월평균(IRLTLT01KRM156N) · 기준금리 = 한국은행 페이지(실패 시 코드의 목록)
  · 수출 = FRED XTEXVA01KRM667S(계절조정, 약 2개월 늦음) · 영업이익 = DART 다중회사 주요계정(fnlttMultiAcnt)
  · 거래대금 = KIS 코스피·코스닥 지수 일봉(누적거래대금) · 고객예탁금·신용융자 = 네이버 증시자금동향

사용: python 425_seasons_collect.py backfill|weekly [--dry]
  backfill = 전체 과거(금리 2005~, 수출 전체, 영업이익 2018~, 거래대금·예탁금 2019~)  · weekly = 최근분만 다시 받아 덮어씀
  --dry    = DB에 아무것도 쓰지 않고 받은 값을 out/*.csv 와 seasons_report.md 로만 남김(읽기는 주식 목록 없이, KIS 토큰 캐시만 읽음)
환경변수: SUPABASE_DB_URL, DART_API_KEY, KIS_APP_KEY, KIS_APP_SECRET
매매·엔진과 무관. 주문 없음."""
import os, re, io, sys, csv, time, json, zipfile, datetime, subprocess
import requests, psycopg2
import xml.etree.ElementTree as ET
from psycopg2.extras import execute_values

MODE = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else "weekly"
DRY = "--dry" in sys.argv
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124"}
KST = datetime.timezone(datetime.timedelta(hours=9))
TODAY = datetime.datetime.now(KST).date()
OUT = "out"; os.makedirs(OUT, exist_ok=True)
REP = []
def log(m=""):
    print(m, flush=True); REP.append(str(m))

def get(url, tries=3, timeout=(15, 60), **kw):
    err = ""
    for k in range(tries):
        try:
            r = requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=timeout, **kw)
            if r.status_code == 200:
                return r
            err = f"HTTP {r.status_code}"
        except Exception as ex:
            err = str(ex)[:80]
        time.sleep(2 * (k + 1))
    log(f"  (받기 실패 {url.split('?')[0]}: {err})")
    return None

def monday(d):
    return d - datetime.timedelta(days=d.weekday())

def dump(name, header, rows):
    with open(f"{OUT}/{name}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(rows)

def span(rows, i=0):
    return f"{len(rows)}행 {rows[0][i]}~{rows[-1][i]}" if rows else "0행"

# ── 1) 기준금리 ────────────────────────────────────────────────────────────────
# 한국은행 '기준금리 변동추이' 페이지 값(2026-12-14 확인). 2008-03 이전은 콜금리 목표.
SEED_BASE = """1999-05-06 4.75|2000-02-10 5.00|2000-10-05 5.25|2001-02-08 5.00|2001-07-05 4.75|2001-08-09 4.50|2001-09-19 4.00|2002-05-07 4.25|2003-05-13 4.00|2003-07-10 3.75|2004-08-12 3.50|2004-11-11 3.25|2005-10-11 3.50|2005-12-08 3.75|2006-02-09 4.00|2006-06-08 4.25|2006-08-10 4.50|2007-07-12 4.75|2007-08-09 5.00|2008-08-07 5.25|2008-10-09 5.00|2008-10-27 4.25|2008-11-07 4.00|2008-12-11 3.00|2009-01-09 2.50|2009-02-12 2.00|2010-07-09 2.25|2010-11-16 2.50|2011-01-13 2.75|2011-03-10 3.00|2011-06-10 3.25|2012-07-12 3.00|2012-10-11 2.75|2013-05-09 2.50|2014-08-14 2.25|2014-10-15 2.00|2015-03-12 1.75|2015-06-11 1.50|2016-06-09 1.25|2017-11-30 1.50|2018-11-30 1.75|2019-07-18 1.50|2019-10-16 1.25|2020-03-17 0.75|2020-05-28 0.50|2021-08-26 0.75|2021-11-25 1.00|2022-01-14 1.25|2022-04-14 1.50|2022-05-26 1.75|2022-07-13 2.25|2022-08-25 2.50|2022-10-12 3.00|2022-11-24 3.25|2023-01-13 3.50|2024-10-11 3.25|2024-11-28 3.00|2025-02-25 2.75|2025-05-29 2.50|2026-07-16 2.75|2026-08-27 3.00|2026-11-26 3.25"""

def base_rates():
    seed = {datetime.date.fromisoformat(a): float(b) for a, b in (x.split() for x in SEED_BASE.split("|"))}
    got = {}
    r = get("https://www.bok.or.kr/portal/singl/baseRate/list.do", params={"dataSeCd": "01", "menuNo": "200643"})
    if r is not None:
        txt = re.sub(r"\s+", " ", r.text)
        for tr in re.findall(r"<tr>(.*?)</tr>", txt):
            td = [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr)]
            if len(td) >= 3 and re.fullmatch(r"\d{4}", td[0]):
                m = re.search(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일", td[1]); v = re.search(r"\d+\.\d+", td[2])
                if m and v:
                    got[datetime.date(int(td[0]), int(m.group(1)), int(m.group(2)))] = float(v.group())
    same = [d for d in seed if d in got and abs(got[d] - seed[d]) < 1e-9]
    if got and len(same) >= len(seed) - 1:
        src, rates = "bok", {**seed, **got}
        new = sorted(d for d in got if d not in seed)
        log(f"- 기준금리: 한국은행 페이지 {len(got)}건, 코드 목록과 {len(same)}/{len(seed)}건 같음" + (f", 새 결정 {', '.join(str(d) for d in new)}" if new else ", 새 결정 없음"))
    else:
        src, rates = "seed", seed
        log(f"- 기준금리: 한국은행 페이지를 못 읽어(읽은 {len(got)}건, 일치 {len(same)}건) 코드의 목록 {len(seed)}건 사용")
    rows = [(d, rates[d], "bok" if src == "bok" and d in got else "seed") for d in sorted(rates)]
    return rows

def rate_on(rows, d):
    v = None
    for e, r, _ in rows:
        if e <= d: v = r
        else: break
    return v

# ── 2) 국고채 10년 ─────────────────────────────────────────────────────────────
def kr10_naver(pages):
    days = {}
    for page in range(1, pages + 1):
        r = get("https://api.stock.naver.com/marketindex/bond/KR10YT=RR/prices", params={"page": page, "pageSize": 60})
        if r is None: break
        try: js = r.json()
        except Exception: break
        if not js: break
        for x in js:
            try: days[x["localTradedAt"][:10]] = float(x["closePrice"])
            except (KeyError, TypeError, ValueError): pass
        time.sleep(0.2)
    wk = {}
    for d in sorted(days):
        wk[monday(datetime.date.fromisoformat(d))] = days[d]   # 주 마지막 거래일 종가
    return wk, len(days)

def fred(sid, start="2000-01-01"):
    r = get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": sid, "cosd": start}, timeout=(15, 90))
    out = {}
    if r is None: return out
    for row in csv.reader(io.StringIO(r.text)):
        if len(row) >= 2 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[0]):
            try: out[datetime.date.fromisoformat(row[0])] = float(row[1])
            except ValueError: pass
    return out

def rate_weekly(base_rows):
    wk, nd = kr10_naver(80 if MODE == "backfill" else 2)
    log(f"- 국고채 10년(네이버): 일별 {nd}개 → 주 {len(wk)}개" + (f" ({min(wk)}~{max(wk)})" if wk else ""))
    fm = fred("IRLTLT01KRM156N") if MODE == "backfill" else {}
    if MODE == "backfill":
        log(f"- 국고채 10년(FRED 월평균): {len(fm)}개월" + (f" ({min(fm)}~{max(fm)})" if fm else " — 실패"))
    first = min(wk) if wk else monday(TODAY)
    start = datetime.date(2005, 1, 3) if MODE == "backfill" else (min(wk) if wk else monday(TODAY) - datetime.timedelta(weeks=2))
    rows, w = [], start
    while w <= monday(TODAY):
        if w in wk: v, s = wk[w], "naver"
        elif w < first and w.replace(day=1) in fm: v, s = fm[w.replace(day=1)], "fred"
        else: v, s = None, None
        rows.append((w, v, s, rate_on(base_rows, w + datetime.timedelta(days=4))))
        w += datetime.timedelta(weeks=1)
    if MODE == "backfill" and wk and fm:   # 겹치는 달에서 두 출처가 비슷한지
        diffs = []
        for m, v in fm.items():
            ws = [x for d, x in wk.items() if d.replace(day=1) == m]
            if len(ws) >= 3: diffs.append(sum(ws) / len(ws) - v)
        if diffs: log(f"  · 겹치는 {len(diffs)}개월: 네이버 주 평균 − FRED 월평균 = 평균 {sum(diffs)/len(diffs):+.3f}%p, 최대 {max(diffs, key=abs):+.3f}%p")
    miss = sum(1 for r in rows if r[1] is None)
    log(f"  · 주간 표 {span(rows)}, 금리 빈 주 {miss}개" + (f" · 최근 {rows[-1][0]} 10년 {rows[-1][1]}% 기준 {rows[-1][3]}%" if rows else ""))
    return rows

# ── 3) 수출 ────────────────────────────────────────────────────────────────────
def exports():
    m = fred("XTEXVA01KRM667S", "1990-01-01")
    if not m:
        log("- 수출(FRED): 실패"); return []
    k = max(m.values())
    div = 1e6 if k > 1e7 else 1.0     # 달러 단위면 백만 달러로
    rows = [(d, round(v / div, 1), "fred") for d, v in sorted(m.items())]
    last = rows[-1]; y = [r for r in rows if r[0] == last[0].replace(year=last[0].year - 1)]
    log(f"- 수출(FRED, 백만 달러, 계절조정): {span(rows)} · 최근 {last[0]:%Y-%m} {last[1]:,.0f}" + (f" (전년 같은 달 대비 {last[1]/y[0][1]*100-100:+.1f}%)" if y else ""))
    return rows

# ── 4) 분기 영업이익(DART) ──────────────────────────────────────────────────────
HOLD_RE = re.compile(r"지주|홀딩스|holdings", re.I)
HOLD_CODES = {"034730": "SK", "003550": "LG", "078930": "GS", "001040": "CJ", "006260": "LS", "000880": "한화", "000150": "두산",
              "267250": "HD현대", "004800": "효성", "000240": "한국앤컴퍼니", "002020": "코오롱", "105560": "KB금융", "402340": "SK스퀘어"}
SEMI = {"005930", "000660"}
RC = {1: "11013", 2: "11012", 3: "11014", 4: "11011"}   # 1분기·반기·3분기·사업보고서
def due(y, q):
    return {1: datetime.date(y, 5, 16), 2: datetime.date(y, 8, 15), 3: datetime.date(y, 11, 15), 4: datetime.date(y + 1, 3, 31)}[q]

def dart_corps(key):
    r = get("https://opendart.fss.or.kr/api/corpCode.xml", params={"crtfc_key": key}, timeout=(15, 120))
    if r is None: return {}
    z = zipfile.ZipFile(io.BytesIO(r.content)); x = ET.fromstring(z.read(z.namelist()[0]))
    out = {}
    for i in x.iter("list"):
        sc = (i.findtext("stock_code") or "").strip()
        if sc: out[sc] = (i.findtext("corp_code"), (i.findtext("corp_name") or "").strip())
    return out

def num(v):
    try: return float(str(v).replace(",", "").strip())
    except Exception: return None

def dart_report(key, ccodes, y, q):
    """{stock_code: (thstrm, add)} 영업이익(원). 회사마다 연결(CFS) 있으면 연결, 없으면 별도."""
    res = {}
    for i in range(0, len(ccodes), 100):
        js = None
        for k in range(4):
            time.sleep(0.15)
            try:
                js = requests.get("https://opendart.fss.or.kr/api/fnlttMultiAcnt.json", params={"crtfc_key": key, "corp_code": ",".join(ccodes[i:i + 100]), "bsns_year": str(y), "reprt_code": RC[q]}, timeout=60).json(); break
            except Exception:
                time.sleep(2 * (k + 1))
        if not js or js.get("status") not in ("000",):
            if js and js.get("status") not in ("013",): log(f"  (DART {y}Q{q} 묶음 {i//100}: {js.get('status')} {js.get('message','')[:40]})")
            continue
        for it in js.get("list", []):
            if it.get("sj_div") != "IS" or not (it.get("account_nm") or "").replace(" ", "").startswith("영업이익"): continue
            if (it.get("currency") or "KRW") != "KRW": continue
            sc = (it.get("stock_code") or "").strip(); fs = it.get("fs_div")
            v = (num(it.get("thstrm_amount")), num(it.get("thstrm_add_amount")))
            if v[0] is None: continue
            if sc not in res or (fs == "CFS" and res[sc][0] != "CFS"):
                res[sc] = (fs, *v)
    return {k: (v[1], v[2]) for k, v in res.items()}

def earnings(con):
    key = os.environ.get("DART_API_KEY", "").strip()
    if not key:
        log("- 영업이익: DART 키 없음 — 건너뜀"); return [], []
    corps = dart_corps(key)
    if not corps:
        log("- 영업이익: DART 회사 목록 실패 — 건너뜀"); return [], []
    excl = {sc: nm for sc, (cc, nm) in corps.items() if sc in HOLD_CODES or HOLD_RE.search(nm)}
    use = {sc: v for sc, v in corps.items() if sc not in excl}
    ccodes = sorted({v[0] for v in use.values()}); bycc = {v[0]: sc for sc, v in use.items()}
    log(f"- 영업이익(DART): 상장 회사 {len(corps)}곳 중 지주회사 {len(excl)}곳 빼고 {len(use)}곳 · 예: {', '.join(list(excl.values())[:8])}")
    if MODE == "backfill": years = range(2018, TODAY.year + 1)
    else: years = range(TODAY.year - 2, TODAY.year + 1)
    raw = {}
    for y in years:
        for q in (1, 2, 3, 4):
            if due(y, q) > TODAY: continue
            raw[(y, q)] = dart_report(key, ccodes, y, q)
            log(f"  · {y}Q{q}: {len(raw[(y, q)])}곳")
    # 분기(3개월) 값으로 정리: 1~3분기는 당기 3개월, 4분기 = 연간 − 3분기 누적(없으면 1~3분기 합)
    qv, chk = {}, [0, 0]
    for (y, q), d in raw.items():
        for sc, (th, add) in d.items():
            if q < 4:
                qv[(y, q, sc)] = th
                if q >= 2 and add is not None and (y, 1, sc) in qv and q == 2:
                    chk[0] += 1
                    if abs(qv[(y, 1, sc)] + th - add) > max(1e8, abs(add) * 0.01): chk[1] += 1
            else:
                r3 = raw.get((y, 3), {}).get(sc)
                cum = r3[1] if r3 and r3[1] is not None else (sum(qv[(y, k, sc)] for k in (1, 2, 3)) if all((y, k, sc) in qv for k in (1, 2, 3)) else None)
                if cum is not None: qv[(y, 4, sc)] = th - cum
    if chk[0]: log(f"  · 점검: 반기 보고서 누적 = 1분기 + 2분기 3개월 값인 회사 {chk[0]-chk[1]}/{chk[0]}곳 (다르면 3개월 값 해석을 다시 봐야 함)")
    qs = sorted({(y, q) for (y, q, _) in qv})
    rows, top = [], []
    for (y, q) in qs:
        cur = {sc: v for (yy, qq, sc), v in qv.items() if (yy, qq) == (y, q)}
        prev = {sc: v for (yy, qq, sc), v in qv.items() if (yy, qq) == (y - 1, q)}
        tot = sum(cur.values()); ex = sum(v for sc, v in cur.items() if sc not in SEMI)
        mt = [sc for sc in cur if sc in prev]
        a1 = sum(cur[s] for s in mt); a0 = sum(prev[s] for s in mt)
        b1 = sum(cur[s] for s in mt if s not in SEMI); b0 = sum(prev[s] for s in mt if s not in SEMI)
        yoy = lambda a, b: round((a / b - 1) * 100, 1) if mt and b > 0 else None
        qend = datetime.date(y, 3 * q, 1) + datetime.timedelta(days=31); qend = qend.replace(day=1) - datetime.timedelta(days=1)
        rows.append((f"{y}Q{q}", qend, round(tot / 1e8), round(ex / 1e8), yoy(a1, a0), yoy(b1, b0), len(cur), len(mt)))
        if (y, q) == qs[-1]:
            nm = {sc: corps[sc][1] for sc in cur}
            top = sorted(cur.items(), key=lambda kv: -abs(kv[1]))[:8]
            log(f"  · {y}Q{q} 영업이익 큰 회사: " + ", ".join(f"{nm[s]} {v/1e12:,.1f}조" for s, v in top))
    for r in rows[-6:]:
        log(f"  · {r[0]}: 합계 {r[2]/1e4:,.1f}조 (반도체 2사 제외 {r[3]/1e4:,.1f}조) · 전년 대비 {r[4]}% (제외 {r[5]}%) · {r[6]}곳, 비교 {r[7]}곳")
    return rows, [(y, q, sc, round(v / 1e8, 1)) for (y, q, sc), v in sorted(qv.items())]

# ── 5) 거래대금·예탁금·신용 ─────────────────────────────────────────────────────
KIS_BASE = "https://openapi.koreainvestment.com:9443"
def kis_token(con):
    try:
        with con.cursor() as c:
            c.execute("select access_token, expires_at from kis_token where key_name='default'")
            row = c.fetchone()
        if row and row[1] and row[1] > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=20):
            return row[0]
    except Exception as ex:
        log(f"  (KIS 토큰 캐시 읽기 실패: {str(ex)[:60]})")
    if DRY:
        return None   # 시험 실행에서는 새로 발급하지 않음(캐시 쓰기 없음)
    try:
        return subprocess.run([sys.executable, "72_kis_token.py"], capture_output=True, text=True, timeout=120).stdout.strip() or None
    except Exception:
        return None

def kis_index(tok, iscd, start):
    hd = {"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {tok}", "appkey": os.environ.get("KIS_APP_KEY", ""),
          "appsecret": os.environ.get("KIS_APP_SECRET", ""), "tr_id": "FHKUP03500100", "custtype": "P"}
    allr, end, seen = {}, TODAY.strftime("%Y%m%d"), set()
    while end not in seen:
        seen.add(end)
        try:
            r = requests.get(f"{KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice", headers=hd, timeout=20,
                             params={"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": iscd, "FID_INPUT_DATE_1": start, "FID_INPUT_DATE_2": end, "FID_PERIOD_DIV_CODE": "D"})
            d = r.json()
        except Exception:
            time.sleep(1); continue
        rows = [x for x in (d.get("output2") or []) if x and x.get("stck_bsop_date")] if d.get("rt_cd") == "0" else []
        if not rows: break
        for x in rows:
            v = num(x.get("acml_tr_pbmn"))
            if v is not None: allr[x["stck_bsop_date"]] = v / 100.0     # 백만원 → 억원
        e = min(x["stck_bsop_date"] for x in rows)
        if e <= start: break
        end = (datetime.datetime.strptime(e, "%Y%m%d") - datetime.timedelta(days=1)).strftime("%Y%m%d")
        time.sleep(0.35)
    return {datetime.date(int(k[:4]), int(k[4:6]), int(k[6:])): v for k, v in allr.items() if k >= start}

def naver_deposit(pages, start):
    out = {}
    for p in range(1, pages + 1):
        r = get("https://finance.naver.com/sise/sise_deposit.naver", params={"page": p})
        if r is None: break
        r.encoding = "euc-kr"
        txt = re.sub(r"\s+", " ", r.text); oldest = None
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", txt):
            m = re.search(r"(\d{2})\.(\d{2})\.(\d{2})", tr)
            if not m: continue
            cells = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", tr)]
            nums = [num(c) for c in cells[1:]]
            nums = [x for x in nums if x is not None]
            if len(nums) < 4: continue
            d = datetime.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
            out[d] = (nums[0], nums[2]); oldest = d     # 고객예탁금, 신용잔고(억원) — 사이에 '증감' 칸
        if oldest is None or oldest < start: break
        time.sleep(0.25)
    return out

def money(con):
    start = datetime.date(2019, 1, 2) if MODE == "backfill" else TODAY - datetime.timedelta(days=30)
    tok = kis_token(con)
    ks = kq = {}
    if tok:
        ks = kis_index(tok, "0001", start.strftime("%Y%m%d")); kq = kis_index(tok, "1001", start.strftime("%Y%m%d"))
        log(f"- 거래대금(KIS 지수 일봉): 코스피 {len(ks)}일, 코스닥 {len(kq)}일" + (f" ({min(ks)}~{max(ks)})" if ks else ""))
    else:
        log("- 거래대금(KIS): 쓸 수 있는 토큰이 없어 건너뜀" + (" (시험 실행은 캐시만 읽음)" if DRY else ""))
    dp = naver_deposit(400 if MODE == "backfill" else 3, start)
    log(f"- 고객예탁금·신용융자(네이버): {len(dp)}일" + (f" ({min(dp)}~{max(dp)})" if dp else " — 실패"))
    days = sorted(set(ks) | set(kq) | {d for d in dp if d >= start})
    rows = [(d, ks.get(d), kq.get(d), dp.get(d, (None, None))[0], dp.get(d, (None, None))[1]) for d in days]
    if rows:
        def mavg(ym, i):
            v = [r[i] for r in rows if r[0].strftime("%Y-%m") == ym and r[i]]
            return sum(v) / len(v) if v else None
        for ym in sorted({r[0].strftime("%Y-%m") for r in rows})[-4:]:
            a, b, c, e = mavg(ym, 1), mavg(ym, 2), mavg(ym, 3), mavg(ym, 4)
            log(f"  · {ym} 일평균: 거래대금 코스피 {a/1e4 if a else 0:,.1f}조 + 코스닥 {b/1e4 if b else 0:,.1f}조 · 예탁금 {c/1e4 if c else 0:,.1f}조 · 신용 {e/1e4 if e else 0:,.1f}조")
    return rows

# ── 저장 ───────────────────────────────────────────────────────────────────────
def upsert(con, sql, rows):
    if not rows: return
    with con.cursor() as c:
        execute_values(c, sql, rows, page_size=1000)

def main():
    log(f"# 시장 사계 수집 — {MODE}{' (시험: DB 쓰지 않음)' if DRY else ''} · {datetime.datetime.now(KST):%Y-%m-%d %H:%M} KST\n")
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True
    if not DRY:
        with con.cursor() as c: c.execute(open("425_seasons.sql", encoding="utf-8").read())
    base = base_rates()
    rw = rate_weekly(base)
    ex = exports()
    eq, eraw = earnings(con)
    mn = money(con)
    dump("base_rate", ["eff_date", "rate", "src"], base); dump("rate_weekly", ["week", "kr10", "kr10_src", "base_rate"], rw)
    dump("exports", ["month", "value_musd", "src"], ex); dump("earnings_q", ["q", "q_end", "op_all", "op_ex_semi", "yoy_all", "yoy_ex_semi", "n_corps", "n_matched"], eq)
    dump("earnings_corp_q", ["year", "q", "stock_code", "op_eok"], eraw); dump("money_daily", ["d", "kospi_amt", "kosdaq_amt", "deposit", "credit"], mn)
    if DRY:
        log("\n시험 실행이라 DB에는 아무것도 쓰지 않았습니다. 받은 값은 out/*.csv(Actions 산출물)에 있습니다.")
    else:
        upsert(con, "insert into season_base_rate(eff_date,rate,src) values %s on conflict(eff_date) do update set rate=excluded.rate, src=excluded.src, updated_at=now()", base)
        upsert(con, """insert into season_rate_weekly(week,kr10,kr10_src,base_rate) values %s on conflict(week) do update set
                       kr10=coalesce(excluded.kr10, season_rate_weekly.kr10), kr10_src=coalesce(excluded.kr10_src, season_rate_weekly.kr10_src), base_rate=excluded.base_rate, updated_at=now()""", rw)
        with con.cursor() as c:   # 결정 이력이 바뀌었을 때 지난 주의 기준금리도 맞춤
            c.execute("update season_rate_weekly w set base_rate=(select rate from season_base_rate b where b.eff_date<=w.week+4 order by eff_date desc limit 1)")
        upsert(con, "insert into season_macro_monthly(month,item,value,src) select v.m::date,'EXP',v.v::numeric,v.s from (values %s) v(m,v,s) on conflict(month,item) do update set value=excluded.value, src=excluded.src, updated_at=now()", ex)
        upsert(con, """insert into season_earnings_q(q,q_end,op_all,op_ex_semi,yoy_all,yoy_ex_semi,n_corps,n_matched) values %s on conflict(q) do update set
                       q_end=excluded.q_end, op_all=excluded.op_all, op_ex_semi=excluded.op_ex_semi, yoy_all=excluded.yoy_all, yoy_ex_semi=excluded.yoy_ex_semi, n_corps=excluded.n_corps, n_matched=excluded.n_matched, updated_at=now()""",
               [r for r in eq if MODE == "backfill" or r[0] >= f"{TODAY.year - 1}Q1"])
        upsert(con, """insert into season_money_daily(d,kospi_amt,kosdaq_amt,deposit,credit) values %s on conflict(d) do update set
                       kospi_amt=coalesce(excluded.kospi_amt, season_money_daily.kospi_amt), kosdaq_amt=coalesce(excluded.kosdaq_amt, season_money_daily.kosdaq_amt),
                       deposit=coalesce(excluded.deposit, season_money_daily.deposit), credit=coalesce(excluded.credit, season_money_daily.credit), updated_at=now()""", mn)
        with con.cursor() as c:
            for t in ("season_base_rate", "season_rate_weekly", "season_macro_monthly", "season_earnings_q", "season_money_daily"):
                c.execute(f"select count(*) from {t}"); log(f"- 저장 후 {t}: {c.fetchone()[0]}행")
    con.close()

if __name__ == "__main__":
    try:
        main()
    finally:
        open("seasons_report.md", "w", encoding="utf-8").write("\n".join(REP) + "\n")
