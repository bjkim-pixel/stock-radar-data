#!/usr/bin/env python3
"""주봉 추세(나스닥 종합·코스피·금리·유가·금) — 글로벌 시황 '주봉 추세' 탭용.

Yahoo 주봉(1wk, 전 기간)을 받아 EMA 20/50/100/200, RSI(14)와 RSI의 14주 이동평균을 계산하고
global_pack(tab='WK') 한 행에 최근 N주만 담아 저장합니다. 200주 EMA 수렴에 긴 이력이 필요해서 2000년부터 받습니다(range=max는 Yahoo가 월·분기봉으로 뭉개서 쓰지 않음).
사용: SUPABASE_DB_URL=... python 122_weekly_trend.py [--report weekly_report.md]
"""
import os, sys, json, time, datetime
import requests, psycopg2
import kis_http   # 연결 재사용·초당 제한 공유(2026-12-23)

# (코드, 이름, Yahoo 티커, 소수자리, 상관 계산 방식: ret=주간 수익률 / diff=주간 변화폭(금리))
SYMS = [("IXIC", "나스닥 종합", "^IXIC", 0, "ret"), ("KS11", "코스피", "^KS11", 0, "ret"), ("KQ11", "코스닥", "^KQ11", 0, "ret"),
        ("TNX", "미국 10년물 금리(%)", "^TNX", 2, "diff"), ("WTI", "WTI 원유(선물, $)", "CL=F", 1, "ret"), ("GOLD", "금(선물, $)", "GC=F", 0, "ret"),
        ("SOX", "필라델피아 반도체지수", "^SOX", 0, "ret"), ("SOXX", "미국 SOXX (반도체 ETF)", "SOXX", 2, "ret"),
        ("SEC", "삼성전자", "005930.KS", 0, "ret"), ("HYX", "SK하이닉스", "000660.KS", 0, "ret"), ("MU", "마이크론", "MU", 2, "ret"),
        ("KR10", "한국 국채 10년 금리(%)", None, 3, "diff"),
        # 2026-12-05 글로벌 시황 '주봉 추세' 확장: 나스닥·코스피와 비교할 지표(비트코인은 Yahoo 이력이 2014-09부터)
        ("BTC", "비트코인($)", "BTC-USD", 0, "ret"), ("COPPER", "구리(선물, $/lb)", "HG=F", 2, "ret"), ("SILVER", "은(선물, $)", "SI=F", 2, "ret"),
        ("DXY", "달러 인덱스", "DX-Y.NYB", 2, "ret"), ("JPYX", "엔화 인덱스(100엔의 달러가치×100)", "JPY=X", 2, "ret"), ("KRWX", "원화 인덱스(1000원의 달러가치×100)", "KRW=X", 2, "ret"), ("VIX", "VIX 변동성", "^VIX", 2, "ret")]   # KR10 은 Yahoo 에 없어 네이버 API 사용(아래 fetch_kr10)
INV = {"JPYX": 10000.0, "KRWX": 100000.0}   # 엔화·원화 인덱스 = K ÷ (통화/달러 환율)
KEEP = 1100         # 화면에 보낼 최근 주 수(약 21년 — 20년 보기 지원)
EMAS = (20, 50, 100, 200)
rep = []
def log(m=""):
    print(m); rep.append(m)

def fetch(ysym):
    err = ""
    for host in ("query1", "query2"):
        try:
            r = requests.get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(ysym)}",
                             params={"interval": "1wk", "period1": int(datetime.datetime(2000, 1, 1, tzinfo=datetime.timezone.utc).timestamp()), "period2": int(time.time()) + 86400}, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
            if r.status_code != 200:
                err = f"HTTP {r.status_code}"; continue
            res = r.json()["chart"]["result"][0]
            off = int(res.get("meta", {}).get("gmtoffset") or 0)
            q = res["indicators"]["quote"][0]
            rows = []
            for t, o, h, l, c in zip(res["timestamp"], q["open"], q["high"], q["low"], q["close"]):
                if None in (o, h, l, c):
                    continue
                d = datetime.datetime.fromtimestamp(t + off, datetime.timezone.utc).date()
                d = d - datetime.timedelta(days=d.weekday())   # 그 주 월요일로 통일(자산 간 주 정렬·잠정봉 중복 제거)
                rows.append((d.isoformat(), float(o), float(h), float(l), float(c)))
            return rows, None
        except Exception as ex:
            err = f"예외 {str(ex)[:80]}"
    return None, err

def fetch_kr10():
    """네이버 '한국 국채 10년'(KR10YT=RR) 일별 시세 → 주봉(월요일 기준) 시가·고가·저가·종가. 네이버가 주는 이력은 약 3~4년이라
    이전 실행에서 저장해 둔 주봉(global_pack WK 의 KR10)과 합쳐 점점 길어지게 합니다."""
    U = "https://api.stock.naver.com/marketindex/bond/KR10YT=RR/prices"
    H = {"User-Agent": "Mozilla/5.0"}
    days = {}
    err = ""
    for page in range(1, 80):
        try:
            r = requests.get(U, params={"page": page, "pageSize": 60}, headers=H, timeout=30)
            if r.status_code != 200:
                err = f"HTTP {r.status_code}"; break
            js = r.json()
        except Exception as ex:
            err = f"예외 {str(ex)[:80]}"; break
        if not js:
            break
        for x in js:
            try:
                days[x["localTradedAt"][:10]] = (float(x["openPrice"]), float(x["highPrice"]), float(x["lowPrice"]), float(x["closePrice"]))
            except (KeyError, TypeError, ValueError):
                pass
        time.sleep(0.2)
    if not days:
        return None, err or "데이터 없음"
    wk = {}
    for d in sorted(days):
        dt = datetime.date.fromisoformat(d); mon = (dt - datetime.timedelta(days=dt.weekday())).isoformat()
        o, h, l, c = days[d]
        if mon not in wk:
            wk[mon] = [o, h, l, c]
        else:
            w = wk[mon]; w[1] = max(w[1], h); w[2] = min(w[2], l); w[3] = c
    return [(k, *wk[k]) for k in sorted(wk)], None

def fred_kr10_weekly():
    """네이버 이력(약 3~4년) 앞쪽을 메우는 한국 장기금리 월간 자료(FRED IRLTLT01KRM156N, OECD) — 월 값을 그 달의 모든 주에 같게(시·고·저·종 동일) 채운다. 실패하면 빈 목록."""
    try:
        r = None
        for k in range(3):   # FRED가 느려서 시간 초과가 잦음 — 최대 3번
            try:
                r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01KRM156N&cosd=2000-01-01", headers={"User-Agent": "Mozilla/5.0"}, timeout=(15, 90))
                if r.status_code == 200: break
                log(f"  (FRED 한국금리 HTTP {r.status_code}, 재시도 {k+1})")
            except Exception as ex:
                log(f"  (FRED 한국금리 시도 {k+1} 실패: {str(ex)[:50]})")
            r = None
        if r is None: return []
        mon = {}
        for ln in r.text.strip().splitlines()[1:]:
            d, _, v = ln.partition(",")
            try: mon[d[:7]] = float(v)
            except ValueError: pass
        out = []; d = datetime.date(2000, 1, 3)
        while d <= datetime.date.today():
            v = mon.get(d.isoformat()[:7])
            if v is not None: out.append((d.isoformat(), v, v, v, v))
            d += datetime.timedelta(days=7)
        return out
    except Exception as ex:
        log(f"  (FRED 한국금리 실패: {str(ex)[:60]})"); return []

def load_old_kr10():
    """이전에 저장한 KR10 주봉(없으면 빈 목록) — 네이버 이력보다 오래된 주를 보존."""
    try:
        conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
        with conn.cursor() as cur:
            cur.execute("select payload from global_pack where tab='WK'")
            row = cur.fetchone()
        conn.close()
        if not row:
            return []
        for it in row[0].get("items", []):
            if it.get("code") == "KR10":
                return list(zip(it["d"], it["o"], it["h"], it["l"], it["c"]))
    except Exception as ex:
        log(f"  (이전 KR10 불러오기 실패: {str(ex)[:60]})")
    return []

def ema(c, n):
    k = 2.0 / (n + 1); out = []; prev = None
    for x in c:
        prev = x if prev is None else x * k + prev * (1 - k)
        out.append(prev)
    return out

def rsi_wilder(c, n=14):
    out = [None] * len(c)
    if len(c) <= n:
        return out
    g = [max(c[i] - c[i - 1], 0) for i in range(1, len(c))]
    l = [max(c[i - 1] - c[i], 0) for i in range(1, len(c))]
    ag = sum(g[:n]) / n; al = sum(l[:n]) / n
    out[n] = 100 - 100 / (1 + ag / al) if al else 100.0
    for i in range(n, len(g)):
        ag = (ag * (n - 1) + g[i]) / n; al = (al * (n - 1) + l[i]) / n
        out[i + 1] = 100 - 100 / (1 + ag / al) if al else 100.0
    return out

def sma(v, n):
    out = []
    for i in range(len(v)):
        w = [x for x in v[max(0, i - n + 1):i + 1] if x is not None]
        out.append(sum(w) / n if len(w) == n else None)
    return out

def r2(x):
    return None if x is None else round(x, 2)

def build(code, name, ysym, dec=0, kind="ret"):
    if code == "KR10":
        rows, err = fetch_kr10()
        old = load_old_kr10()
        if old:
            mp = {r[0]: r for r in old}
            for r in (rows or []):
                mp[r[0]] = r                      # 새로 받은 값이 우선
            rows = [mp[k] for k in sorted(mp)]
        if rows:   # 가장 오래된 네이버·저장 주보다 앞은 FRED 월간 값으로 채움(20년 차트용)
            first = min(r[0] for r in rows)
            rows = [r for r in fred_kr10_weekly() if r[0] < first] + rows
    else:
        rows, err = fetch(ysym)
        if rows and code in INV:   # 환율(통화/달러)을 뒤집어 '그 통화의 가치' 인덱스로: 오르면 그 통화가 강해짐. 고가·저가는 뒤바뀜
            K = INV[code]; ok = []
            for i, r in enumerate(rows):   # Yahoo 환율 자료의 이상치(순간 오류값) 제거: 주변 9주 종가 중앙값의 0.7~1.4배 밖이면 버림
                nb = sorted(x[4] for x in rows[max(0, i - 4):i + 5] if x[4] > 0)
                if not nb or min(r[1:5]) <= 0: continue
                med = nb[len(nb) // 2]
                if all(0.7 * med <= v <= 1.4 * med for v in r[1:5]): ok.append(r)
            if len(rows) - len(ok): log(f"  ({code}: 이상치 {len(rows) - len(ok)}주 제외)")
            rows = [(r[0], K / r[1], K / r[3], K / r[2], K / r[4]) for r in ok]
    if not rows:
        log(f"- {code}: 실패 ({err})"); return None
    # 같은 주가 중복으로 오면(현재 주 잠정봉) 마지막 값만
    dd = {}
    for r in rows: dd[r[0]] = r
    rows = [dd[k] for k in sorted(dd)]
    c = [r[4] for r in rows]
    E = {n: ema(c, n) for n in EMAS}
    rs = rsi_wilder(c); rm = sma(rs, 14)
    a = max(0, len(rows) - KEEP)
    sl = lambda v: [r2(x) for x in v[a:]]
    it = {"code": code, "n": name, "dec": dec, "kind": kind, "d": [r[0] for r in rows[a:]],
          "o": sl([r[1] for r in rows]), "h": sl([r[2] for r in rows]), "l": sl([r[3] for r in rows]), "c": sl(c),
          "rsi": sl(rs), "rsm": sl(rm)}
    for n in EMAS: it[f"e{n}"] = sl(E[n])
    last = len(c) - 1
    it["last"] = {"c": r2(c[last]), "dev200": r2((c[last] / E[200][last] - 1) * 100), "dev20": r2((c[last] / E[20][last] - 1) * 100),
                  "rsi": r2(rs[last]), "weeks": len(rows), "first": rows[0][0]}
    log(f"- {code}: 주봉 {len(rows)}개({rows[0][0]}~{rows[-1][0]}) · 종가 {c[last]:,.2f} · EMA200 {E[200][last]:,.2f}({it['last']['dev200']:+.1f}%) · RSI {it['last']['rsi']}")
    if len(rows) < 260:
        log(f"  ⚠ 이력이 {len(rows)}주뿐 — 200주 EMA가 덜 수렴했을 수 있음")
    return it

def main():
    rp = sys.argv[sys.argv.index("--report") + 1] if "--report" in sys.argv else None
    log(f"# 주봉 추세 수집 ({datetime.datetime.utcnow():%Y-%m-%d %H:%M} UTC)")
    items = [x for x in (build(*s) for s in SYMS) if x]
    ok = bool(items)
    if ok:
        pack = {"tab": "WK", "as_of": max(x["d"][-1] for x in items), "items": items,
                "note": "EMA 20·50·100·200(주봉) · RSI(14) + 14주 이동평균 · 데이터 Yahoo Finance(선물은 연속월물 기준)"}
        js = json.dumps(pack, ensure_ascii=False, separators=(",", ":"))
        conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
        with conn.cursor() as cur:
            cur.execute("""insert into global_pack (tab, as_of, payload, updated_at) values ('WK',%s,%s::jsonb, now())
                           on conflict (tab) do update set as_of=excluded.as_of, payload=excluded.payload, updated_at=now()""",
                        (pack["as_of"], js))
        conn.commit(); conn.close()
        log(f"- 저장 완료 · {len(js)/1024:.0f}KB")
        open("pack_WK.json", "w", encoding="utf-8").write(js)
    if rp: open(rp, "w", encoding="utf-8").write("\n".join(rep) + "\n")
    sys.exit(0 if ok else 1)

if __name__ == "__main__":
    main()
