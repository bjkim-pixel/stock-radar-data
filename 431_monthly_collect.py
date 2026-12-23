# -*- coding: utf-8 -*-
"""종목상세 '5년 월봉' 차트용 월봉 수집 — 2026-12-16 bj 승인(1단계: 표 + 5종목 시험).
KIS inquire-daily-itemchartprice(FHKST03010100) 기간=월(M), 수정주가, 2022-01 ~ 오늘. 한 종목 한 번 호출로 60개월.
매번 2022-01부터 다시 받아 덮어써서 이번 달 캔들과 분할 등 수정주가 변화를 함께 고칩니다.
사용법: python 431_monthly_collect.py test [코드,코드..]   # 기본 5종목
        python 431_monthly_collect.py all                 # 거래 중인 보통주 전체(stocks STOCK, is_active)
환경변수: KIS_APP_KEY, KIS_APP_SECRET, SUPABASE_DB_URL, DRY=true 면 DB에 쓰지 않음(표 만들기도 안 함)
결과 리포트: monthly_report.md (2025-09 이후 달은 daily_price로 만든 월봉과 비교)"""
import os, sys, time, datetime as dt, importlib, requests, psycopg2
import kis_http   # 연결 재사용·초당 제한 공유(2026-12-23)
from psycopg2.extras import execute_values

MODE = sys.argv[1] if len(sys.argv) > 1 else "test"
TEST_CODES = ["005930", "000660", "035420", "247540", "373220"]   # 삼성전자·SK하이닉스·NAVER·에코프로비엠(코스닥)·LG에너지솔루션(2022-01-27 상장)
CODES_ARG = [c for c in (sys.argv[2].split(",") if len(sys.argv) > 2 else []) if c]
DRY = os.environ.get("DRY", "false").lower() == "true"
START = "20220101"
KIS_KEY = os.environ["KIS_APP_KEY"]; KIS_SECRET = os.environ["KIS_APP_SECRET"]
BASE = "https://openapi.koreainvestment.com:9443"
TODAY = (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True; cur = con.cursor()
tok = importlib.import_module("72_kis_token").get_token_cached()
L = ["# 월봉 수집 리포트", f"- 실행 {TODAY} KST · 모드 {MODE} · {'DRY(저장 안 함)' if DRY else '저장'}"]

if not DRY:
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "431_stock_monthly.sql"), encoding="utf-8").read())

if MODE == "all":
    cur.execute("select code,name from stocks where is_active and security_type='STOCK' and code ~ '^[0-9A-Z]{6}$' order by code")
    STK = cur.fetchall()
else:
    codes = CODES_ARG or TEST_CODES
    cur.execute("select code,name from stocks where code = any(%s)", (codes,))
    nm = dict(cur.fetchall()); STK = [(c, nm.get(c, c)) for c in codes]
L.append(f"- 대상 {len(STK)}종목")

def num(v):
    try: return float(str(v).replace(",", "").strip())
    except Exception: return None
def hdr(): return {"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {tok}", "appkey": KIS_KEY, "appsecret": KIS_SECRET, "tr_id": "FHKST03010100", "custtype": "P"}
@kis_http.memo
def monthly(code):
    """2022-01 ~ 오늘. KIS가 한 번에 59개월만 주는 것이 확인돼(12-16 시험) 앞쪽이 비면 한 번 더 받아 합침"""
    rows = monthly1(code, START, TODAY.strftime("%Y%m%d"))
    have = {r[1] for r in rows}
    if rows and min(have) > dt.date(2022, 1, 1):
        end = (min(have) - dt.timedelta(days=1)).strftime("%Y%m%d")
        rows += [r for r in monthly1(code, START, end) if r[1] not in have]
    return rows
def monthly1(code, d1, d2):
    for k in range(4):
        time.sleep(0.13)
        try:
            j = requests.get(BASE + "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", timeout=30, headers=hdr(),
                params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": d1, "FID_INPUT_DATE_2": d2, "FID_PERIOD_DIV_CODE": "M", "FID_ORG_ADJ_PRC": "0"}).json()
        except Exception:
            time.sleep(1.5); continue
        if j.get("rt_cd") != "0":
            time.sleep(1.5)
            if k == 3: raise RuntimeError(str(j.get("msg1")).strip())
            continue
        out = []
        for r in j.get("output2") or []:
            d = r.get("stck_bsop_date"); c = num(r.get("stck_clpr"))
            if not d or not c or c <= 0: continue
            day = dt.datetime.strptime(d, "%Y%m%d").date()
            out.append((code, day.replace(day=1), day, num(r.get("stck_oprc")), num(r.get("stck_hgpr")), num(r.get("stck_lwpr")), c,
                        int(num(r.get("acml_vol")) or 0), int(num(r.get("acml_tr_pbmn")) or 0)))
        return out
    raise RuntimeError("월봉 조회 실패")

saved = 0; bad = []; spans = []; allrows = {}
kis_http.require()
for i, (code, name) in enumerate(kis_http.ahead(STK, lambda r: monthly(r[0])), 1):
    try:
        rows = monthly(code)
        if not rows: bad.append(f"{name}({code}) 월봉 없음"); continue
        allrows[code] = rows
        if not DRY:
            execute_values(cur, """insert into stock_monthly(code,ym,last_date,open,high,low,close,volume,trade_amount) values %s
                on conflict(code,ym) do update set last_date=excluded.last_date,open=excluded.open,high=excluded.high,low=excluded.low,
                close=excluded.close,volume=excluded.volume,trade_amount=excluded.trade_amount,collected_at=now()""", rows)
        saved += len(rows)
        ms = sorted(r[1] for r in rows); spans.append((code, name, ms[0], ms[-1], len(rows)))
    except Exception as e:
        bad.append(f"{name}({code}) 오류 {e}"); print("FAIL", code, e, flush=True)
    if i % 50 == 0: print(f"{i}/{len(STK)}", flush=True)

L.append(f"- 받은 월봉 {saved}행 · 실패 {len(bad)}")
L += ["  - " + b for b in bad[:40]]
if MODE != "all":
    L.append("\n## 종목별 기간"); L += [f"- {n}({c}) {a:%Y-%m} ~ {b:%Y-%m} · {k}개월" for c, n, a, b, k in spans]

# 2025-09 이후 달: daily_price(원주가)로 만든 월봉과 비교 — 분할 등이 없으면 같아야 함
def cmp_codes():
    codes = list(allrows)[:200] if MODE == "all" else list(allrows)
    if not codes: return
    cur.execute("""with d as (select code, date_trunc('month',trade_date)::date ym, trade_date, open, high, low, close, volume from daily_price
                     where code = any(%s) and trade_date >= '2025-09-01' and coalesce(volume,0) > 0)
                   select code, ym, (array_agg(open order by trade_date))[1], max(high), min(low), (array_agg(close order by trade_date desc))[1], sum(volume)
                   from d group by 1,2""", (codes,))
    dp = {(r[0], r[1]): r[2:] for r in cur.fetchall()}
    n = ok = 0; diff = []
    for code, rows in allrows.items():
        for r in rows:
            k = (code, r[1]); x = dp.get(k)
            if not x: continue
            n += 1
            o, h, l, c, v = [float(z) if z is not None else None for z in x]
            same = all(a is not None and b is not None and abs(a - b) <= max(1.0, abs(b) * 0.001) for a, b in ((r[3], o), (r[4], h), (r[5], l), (r[6], c)))
            if same: ok += 1
            elif len(diff) < 25: diff.append(f"  - {code} {r[1]:%Y-%m}: KIS 시{r[3]:,.0f} 고{r[4]:,.0f} 저{r[5]:,.0f} 종{r[6]:,.0f} / 일봉 시{o or 0:,.0f} 고{h or 0:,.0f} 저{l or 0:,.0f} 종{c or 0:,.0f}")
    L.append(f"\n## 일봉(2025-09~)과 비교\n- 비교한 달 {n} · 시가·고가·저가·종가 모두 같음 {ok} · 다름 {n-ok}")
    L.extend(diff)
try: cmp_codes()
except Exception as e: L.append(f"- 비교 실패: {e}")

if MODE != "all":
    L.append("\n## 표본(삼성전자 최근 6개월)")
    for r in sorted(allrows.get("005930", []), key=lambda r: r[1])[-6:]:
        L.append(f"- {r[1]:%Y-%m} (마지막 {r[2]}) 시{r[3]:,.0f} 고{r[4]:,.0f} 저{r[5]:,.0f} 종{r[6]:,.0f} 거래량 {r[7]:,}")
if not DRY:
    cur.execute("select count(*), count(distinct code), pg_size_pretty(pg_total_relation_size('stock_monthly')) from stock_monthly")
    a, b, s = cur.fetchone(); L.append(f"\n- 표 stock_monthly 지금 {a}행 · {b}종목 · {s}")
open("monthly_report.md", "w", encoding="utf-8").write("\n".join(L) + "\n")
print("\n".join(L))
if MODE == "all" and len(bad) > len(STK) * 0.1: sys.exit(1)
