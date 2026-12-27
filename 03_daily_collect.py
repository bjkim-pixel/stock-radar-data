# -*- coding: utf-8 -*-
"""
STOCK RADAR · KIS API 일별 데이터 수집
=======================================
GitHub Actions에서 매 거래일 16:05 KST(07:05 UTC)에 자동 실행됩니다.

필요 환경변수
  KIS_APP_KEY       KIS Open API 앱키
  KIS_APP_SECRET    KIS Open API 앱시크릿
  SUPABASE_DB_URL   Supabase Session pooler URI

사용법
  python 03_daily_collect.py                  # 오늘 수집
  python 03_daily_collect.py 20260815         # 특정 날짜 재수집
  python 03_daily_collect.py --debug 005930   # 삼성전자 API 응답 확인 (필드명 검증)
"""
import os, sys, time, datetime, json, threading
import requests, psycopg2
import kis_http   # 연결 재사용·초당 제한 공유 + 연속 연결 실패(ConnectTimeout) 조기 중단 → kis_retry.yml(2026-12-24)
from psycopg2.extras import execute_values
from concurrent.futures import ThreadPoolExecutor, as_completed

# ── 설정 ──────────────────────────────────────────────────────────────────────
KIS_KEY    = os.environ.get("KIS_APP_KEY", "")
KIS_SECRET = os.environ.get("KIS_APP_SECRET", "")
KIS_BASE   = "https://openapi.koreainvestment.com:9443"
DB_URL     = os.environ.get("SUPABASE_DB_URL", "")

WORKERS  = 10   # 동시 처리 워커 수
MAX_RPS  = 12   # 전역 최대 API 호출 속도
# 2026-09-15: 18 → 12. KIS "초당 20건"은 앱키 단위 한도라 이 스크립트 혼자
# 지키는 것만으로는 부족하다 — 릴레이 서버(server.js)가 장중 내내 같은 앱키로
# 호출하고 있어 합산이 한도를 넘는다. 워크플로 쪽은 concurrency group
# "kis-rest-batch"로 배치끼리의 동시 실행을 막았고, 남는 상시 소비자인
# 릴레이(최대 5건/초)와 합쳐도 17건/초로 한도 안에 들도록 12로 낮춘다.
# 전 종목 1회 수집 소요는 약 7분 → 10분으로 늘어난다.
BATCH    = 500
FLOW_UNIT = 1_000_000   # KIS 수급 금액은 '백만원' 단위 → 원으로 변환

# ── 전역 속도 제한기 (토큰 버킷) ──────────────────────────────────────────────
class RateLimiter:
    """모든 워커가 공유하는 속도 제한기 — 전체 호출이 MAX_RPS를 넘지 않도록 제어"""
    def __init__(self, max_rps):
        self.min_interval = 1.0 / max_rps
        self.lock = threading.Lock()
        self.last_call = 0.0

    def acquire(self):
        with self.lock:
            now = time.time()
            wait = self.min_interval - (now - self.last_call)
            if wait > 0:
                time.sleep(wait)
            self.last_call = time.time()

_rate = RateLimiter(MAX_RPS)
_PROGRAM_DEBUG = None  # fetch_program() 첫 응답 원문 (ingest_log에 기록해 필드명 확인용)

# ── 입력 파싱 ─────────────────────────────────────────────────────────────────
DEBUG_MODE  = False
DEBUG_CODE  = None
PARTIAL     = False   # --partial: 장중 스냅샷(당일 미확정 시세) — is_partial=True로 적재
# 2026-12-11: 러너는 UTC라 date.today()는 KST 00~09시에 "어제"가 된다 → KST 기준으로 계산
_KST_NOW = datetime.datetime.utcnow() + datetime.timedelta(hours=9)
TARGET_DATE = _KST_NOW.strftime("%Y%m%d")
_DATE_GIVEN = False

_args = [a for a in sys.argv[1:] if a != "--partial"]
if "--partial" in sys.argv[1:]:
    PARTIAL = True

# 2026-09-15: 장중 스냅샷(--partial)에서는 수급·프로그램매매 API를 호출하지 않습니다.
#
#   KIS의 investor-trade-by-stock-daily / program-trade-by-stock-daily는 장중에
#   **당일 행을 내려주지 않는 경우가 많습니다**(전일자 확정분만 반환).
#   이 스크립트의 pick_row_for_date()는 TARGET_DATE와 일치하는 행만 채택하므로,
#   당일 행이 없으면 받아온 응답을 그대로 버립니다 = 호출이 순수한 낭비입니다.
#   수급·프로그램 확정값은 어차피 16:05~20:05 KST의 daily_collect(확정 수집,
#   PARTIAL=False)가 9회에 걸쳐 채웁니다.
#
#   효과: 장중 1회 호출이 종목당 3건 → 1건. intraday_collect.yml이 하루 23회
#   도는 것을 감안하면 하루 약 17만 건 → 약 5.8만 건으로 줄어듭니다.
#   (KIS 한도 위반은 아니지만 개인 계정으로는 과한 양이었습니다.)
#
#   만약 장중 수급이 실제로 필요하다고 확인되면 PARTIAL_WITH_FLOW=1 환경변수로
#   예전 동작(3건 호출)을 그대로 되살릴 수 있습니다.
PARTIAL_WITH_FLOW = os.environ.get("PARTIAL_WITH_FLOW", "") == "1"
SKIP_FLOW = PARTIAL and not PARTIAL_WITH_FLOW
if len(_args) >= 1:
    if _args[0] == "--debug":
        DEBUG_MODE = True
        DEBUG_CODE = _args[1] if len(_args) > 1 else "005930"
    elif _args[0].isdigit() and len(_args[0]) == 8:
        TARGET_DATE = _args[0]
        _DATE_GIVEN = True

# 2026-12-11: 08:50 KST 수집이 장 시작 전 현재가(거래량 2~35주)를 전날 행에 덮어써 12/10 거래대금·대형5 차트가 무너짐
#   → 날짜를 직접 주지 않은 정규(비잠정) 수집은 장 마감(15:40 KST) 전에는 아무것도 쓰지 않고 끝낸다
if not PARTIAL and not _DATE_GIVEN and not DEBUG_MODE and (_KST_NOW.hour, _KST_NOW.minute) < (15, 40):
    print(f"⏸️ KST {_KST_NOW:%H:%M} — 장 마감 전 정규 수집은 건너뜁니다(잠정 수집은 --partial 사용)")
    sys.exit(0)

TARGET_DATE_ISO = f"{TARGET_DATE[:4]}-{TARGET_DATE[4:6]}-{TARGET_DATE[6:]}"

# ── 환경변수 체크 ─────────────────────────────────────────────────────────────
if not KIS_KEY or not KIS_SECRET:
    sys.exit("❌ KIS_APP_KEY / KIS_APP_SECRET 환경변수를 설정하세요.")
if not DB_URL:
    sys.exit("❌ SUPABASE_DB_URL 환경변수를 설정하세요.")

print(f"▶ 수집 날짜: {TARGET_DATE_ISO}  (워커: {WORKERS}개, 최대 {MAX_RPS}건/초)")

# ── 유틸 ──────────────────────────────────────────────────────────────────────
def safe_int(v, default=0):
    try:
        s = str(v).replace(",", "").strip()
        if s in ("", "-", "None"):
            return default
        return int(float(s))
    except:
        return default

def safe_float(v, default=0.0):
    try:
        s = str(v).replace(",", "").strip()
        return float(s) if s not in ("", "-") else default
    except:
        return default


def pick(row, *names):
    """후보 키를 순서대로 찾아 첫 번째로 존재하는 값을 반환.
    KIS 응답의 키 이름이 엔드포인트/문서마다 달라서 하나만 하드코딩하면
    조용히 0이 저장됩니다. 후보를 나열해 두면 어느 쪽이 와도 잡힙니다."""
    if not row:
        return None
    for n in names:
        if n in row and str(row[n]).strip() not in ("", "-"):
            return row[n]
    return None

# ── KIS 공통 ──────────────────────────────────────────────────────────────────
def kis_headers(token, tr_id):
    return {
        "Content-Type": "application/json; charset=utf-8",
        "authorization": f"Bearer {token}",
        "appkey": KIS_KEY,
        "appsecret": KIS_SECRET,
        "tr_id": tr_id,
        "custtype": "P",
    }

def get_token():
    # KIS는 앱키당 토큰 발급을 1분에 1회로 제한합니다. 같은 워크플로 안에서
    # 다른 스크립트가 이미 발급받은 토큰이 있으면(KIS_ACCESS_TOKEN 환경변수)
    # 그걸 재사용해 재발급 시도로 인한 403을 피합니다.
    reuse = os.environ.get("KIS_ACCESS_TOKEN", "")
    if reuse:
        print("  기존 토큰 재사용 (KIS_ACCESS_TOKEN 환경변수)")
        return reuse
    r = requests.post(
        f"{KIS_BASE}/oauth2/tokenP",
        json={"grant_type": "client_credentials",
              "appkey": KIS_KEY, "appsecret": KIS_SECRET},
        timeout=15
    )
    r.raise_for_status()
    d = r.json()
    print(f"  토큰 발급 완료 (만료: {d.get('access_token_token_expired', '?')})")
    return d["access_token"]

# ── KIS: 주식 현재가 조회 ─────────────────────────────────────────────────────
def fetch_price(token, code, retries=2):
    """2026-09-12: fetch_program()과 같은 이유로 재시도 추가 — 이전엔 타임아웃
    /5xx 같은 일시적 오류가 나면 그 즉시 None을 반환해 그 종목이 그날 통째로
    빠졌음(효성중공업 사고와 같은 유형이 이 함수·fetch_investor에는 아직
    남아있었음)."""
    r = None
    for attempt in range(retries + 1):
        _rate.acquire()   # 전역 속도 제한
        try:
            r = requests.get(
                f"{KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-price",
                headers=kis_headers(token, "FHKST01010100"),
                params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code},
                timeout=10
            )
        except Exception:
            if attempt < retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            return None
        if r.status_code == 200:
            break
        if attempt < retries and r.status_code >= 500:
            time.sleep(0.5 * (attempt + 1))
            continue
        return None
    if r is None or r.status_code != 200:
        return None
    d = r.json()
    if d.get("rt_cd") != "0":
        return None
    return d.get("output")

# ── KIS: 프로그램 매매 일별 ───────────────────────────────────────────────────
# 2026-08-26 확정: 예전 코드가 쓰던 FHPST02320000 + /program-trade-by-stock 은
# 실제로는 "시간외단일가"(ovtm_untp_*) 데이터를 반환하는 잘못된 tr_id/URL
# 조합이었음 (ingest_log.program_debug 기록으로 확인). 공식 예제
# (koreainvestment/open-trading-api, examples_llm/domestic_stock/
#  program_trade_by_stock_daily)를 참고해 올바른 값으로 교체:
#   URL:   /uapi/domestic-stock/v1/quotations/program-trade-by-stock-daily
#   tr_id: FHPPG04650201
#   응답:  output(배열, 최근 거래일들) — 금액은 전부 whol_smtn_*_tr_pbmn.
#          이름과 달리 이미 '원' 단위라 그대로 저장 (아래 ramt() 참고).
def fetch_program(token, code, date_str, retries=2):
    """국내주식 종목별 프로그램매매추이(일별) [국내주식-113].
    output: 최근 거래일 배열. 날짜 일치 행이 기준일 데이터.
    2026-08-26: 재시도가 없어 일시적 오류(타임아웃/5xx) 시 그날은 그냥 None을
    반환하고 넘어갔고, upsert 대상에서 빠지면서 그 종목의 DB 행이 예전 값
    그대로 남는 사고가 있었음(효성중공업). 04_backfill.py와 동일하게 재시도 추가."""
    d = None
    for attempt in range(retries + 1):
        _rate.acquire()
        try:
            r = requests.get(
                f"{KIS_BASE}/uapi/domestic-stock/v1/quotations/program-trade-by-stock-daily",
                headers=kis_headers(token, "FHPPG04650201"),
                params={
                    "FID_COND_MRKT_DIV_CODE": "J",
                    "FID_INPUT_ISCD":         code,
                    "FID_INPUT_DATE_1":       date_str,
                },
                timeout=10
            )
        except Exception:
            if attempt < retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            return None

        if r.status_code == 200:
            d = r.json()
            break
        if attempt < retries and r.status_code >= 500:
            time.sleep(0.5 * (attempt + 1))
            continue
        return None

    if d is None:
        return None
    if d.get("rt_cd") != "0":
        return None

    rows = [x for x in (d.get("output") or []) if x]

    # 첫 1회만: 필드명 확인용 (ingest_log에도 기록 — GitHub Actions 로그는
    # 프록시로 못 보므로 Supabase SQL Editor에서: select message from
    # ingest_log where job='program_debug' order by ran_at desc limit 1;)
    if not getattr(fetch_program, "_logged", False):
        fetch_program._logged = True
        if rows:
            print(f"[prog output[0] keys] {list(rows[0].keys())}", file=sys.stderr, flush=True)
            print(f"[prog output[0] vals] {dict(rows[0])}", file=sys.stderr, flush=True)
        global _PROGRAM_DEBUG
        _PROGRAM_DEBUG = {
            "code": code,
            "output_0": dict(rows[0]) if rows else None,
        }

    # 날짜 일치 행 우선, 없으면 최신 행(첫 번째)으로 대체
    for row in rows:
        if str(row.get("stck_bsop_date", "")).strip() == date_str:
            return row
    return rows[0] if rows else None

# ── KIS: 일별 투자자별 순매수 ─────────────────────────────────────────────────
def fetch_investor(token, code, date_str, retries=2):
    """2026-09-12: fetch_program()과 같은 이유로 재시도 추가."""
    r = None
    for attempt in range(retries + 1):
        _rate.acquire()   # 전역 속도 제한
        try:
            r = requests.get(
                f"{KIS_BASE}/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily",
                headers=kis_headers(token, "FHPTJ04160001"),
                params={
                    # 2026-08-19 진단으로 확정된 파라미터.
                    # MKSC_SHRN_ISCD / STRT_BSNS_DT 계열은 이 엔드포인트가 받지
                    # 않습니다(rt_cd=2 "NOT FOUND [FID_COND_MRKT_DIV_CODE]"로
                    # 조용히 실패했었음).
                    "FID_COND_MRKT_DIV_CODE": "J",
                    "FID_INPUT_ISCD": code,
                    "FID_INPUT_DATE_1": date_str,   # 기준일 → 과거 30거래일 반환
                    "FID_ORG_ADJ_PRC": "0",
                    "FID_ETC_CLS_CODE": "0",
                },
                timeout=10
            )
        except Exception:
            if attempt < retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            return None
        if r.status_code == 200:
            break
        if attempt < retries and r.status_code >= 500:
            time.sleep(0.5 * (attempt + 1))
            continue
        return None
    if r is None or r.status_code != 200:
        return None
    d = r.json()
    if d.get("rt_cd") != "0":
        return None
    rows = [x for x in (d.get("output2") or []) if x]
    if not rows:
        return None
    # 첫 행이 기준일. 혹시 어긋나면 날짜가 일치하는 행을 찾습니다.
    # 2026-12-18: 종가를 이 응답에서 쓰므로 전일 종가(_prev_clpr)도 붙여 둡니다.
    for i, r0 in enumerate(rows):
        if str(r0.get("stck_bsop_date", "")).strip() == date_str:
            if i + 1 < len(rows):
                r0["_prev_clpr"] = rows[i + 1].get("stck_clpr")
                r0["_prev_row"] = rows[i + 1]            # 2026-12-23: 전 거래일 확정값(아래 PREV_FIX_SQL)
                r0["_prev2_clpr"] = rows[i + 2].get("stck_clpr") if i + 2 < len(rows) else None
            return r0
    return None

# ── DB: 종목 목록 조회 ────────────────────────────────────────────────────────
def load_stocks():
    with psycopg2.connect(DB_URL) as c, c.cursor() as cur:
        cur.execute("SELECT code FROM stocks WHERE security_type = 'STOCK' ORDER BY code")
        return [r[0] for r in cur.fetchall()]

# ── KIS: 정규장 종가(15:30 단일가) ─────────────────────────────────────────────
def pick_close(rows, date_str):
    """KRX(J) 분봉 행에서 정규장 종가: 15:30:00~15:39 의 마지막 체결 봉, 없으면(정규장 마감 무렵 거래 없음) 0."""
    best = None
    for x in rows or []:
        d = str(x.get("stck_bsop_date") or "").strip()
        t = str(x.get("stck_cntg_hour") or "").strip().zfill(6)
        if (d and d != date_str) or not ("153000" <= t < "154000") or safe_int(x.get("cntg_vol")) <= 0:
            continue
        if best is None or t > best[0]:
            best = (t, safe_int(x.get("stck_prpr")))
    return best[1] if best else 0

def fetch_close1530(token, code, date_str):
    """2026-12-23: 당일 저녁의 일별 응답(stck_clpr)도 시간외 가격이 섞여 있어(12/18·21·22 종목 70~80% 어긋남)
    오늘 종가는 분봉의 15:30 단일가로 확인한다. 못 구하면 0(→ 일별 응답 값 사용, 다음 거래일 수집 때 확정값으로 고침)."""
    for attempt in range(2):
        _rate.acquire()
        try:
            r = requests.get(
                f"{KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice",
                headers=kis_headers(token, "FHKST03010200"),
                params={"FID_ETC_CLS_CODE": "", "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code,
                        "FID_INPUT_HOUR_1": "153900", "FID_PW_DATA_INCU_YN": "N"}, timeout=10)
            d = r.json()
            if r.status_code == 200 and d.get("rt_cd") == "0":
                return pick_close(d.get("output2"), date_str)
        except Exception:
            pass
        time.sleep(0.5)
    return 0

# ── DB: UPSERT ────────────────────────────────────────────────────────────────
PRICE_SQL = """
INSERT INTO daily_price
  (trade_date, code, open, high, low, close, volume,
   trade_amount, market_cap, listed_shares, change_pct, source, is_partial)
VALUES %s
ON CONFLICT (trade_date, code) DO UPDATE SET
  -- 2026-12-11: 같은 날 누적 거래량은 줄지 않는다 → 새 값의 거래량이 기존보다 작으면(장 시작 전 값 등) 가격·거래량 모두 기존 값 유지
  open=CASE WHEN COALESCE(EXCLUDED.volume,0)>=COALESCE(daily_price.volume,0) THEN EXCLUDED.open ELSE daily_price.open END,
  high=CASE WHEN COALESCE(EXCLUDED.volume,0)>=COALESCE(daily_price.volume,0) THEN EXCLUDED.high ELSE daily_price.high END,
  low=CASE WHEN COALESCE(EXCLUDED.volume,0)>=COALESCE(daily_price.volume,0) THEN EXCLUDED.low ELSE daily_price.low END,
  close=CASE WHEN COALESCE(EXCLUDED.volume,0)>=COALESCE(daily_price.volume,0) THEN EXCLUDED.close ELSE daily_price.close END,
  -- 2026-12-10: 이른 아침 재수집이 전날 행의 거래량·거래대금을 0으로 덮어써 12/7·12/9 거래대금이 통째로 비었음 → 0·빈값으로는 기존 양수 값을 덮지 않는다
  volume=CASE WHEN COALESCE(EXCLUDED.volume,0)>=COALESCE(daily_price.volume,0) AND COALESCE(EXCLUDED.volume,0)>0 THEN EXCLUDED.volume ELSE COALESCE(NULLIF(daily_price.volume,0), EXCLUDED.volume) END,
  trade_amount=CASE WHEN COALESCE(EXCLUDED.volume,0)>=COALESCE(daily_price.volume,0) AND COALESCE(EXCLUDED.trade_amount,0)>0 THEN EXCLUDED.trade_amount ELSE COALESCE(NULLIF(daily_price.trade_amount,0), EXCLUDED.trade_amount) END,
  market_cap=EXCLUDED.market_cap,
  listed_shares=EXCLUDED.listed_shares, change_pct=EXCLUDED.change_pct,
  source=EXCLUDED.source, is_partial=EXCLUDED.is_partial,
  collected_at=now()
"""
FLOW_SQL = """
INSERT INTO daily_flow
  (trade_date, code, foreign_net, inst_net,
   fin_inv_net, inv_trust_net, pe_net, pension_net,
   individual_net, corp_other_net, source, is_partial)
VALUES %s
ON CONFLICT (trade_date, code) DO UPDATE SET
  foreign_net=EXCLUDED.foreign_net, inst_net=EXCLUDED.inst_net,
  fin_inv_net=EXCLUDED.fin_inv_net, inv_trust_net=EXCLUDED.inv_trust_net,
  pe_net=EXCLUDED.pe_net, pension_net=EXCLUDED.pension_net,
  individual_net=EXCLUDED.individual_net, corp_other_net=EXCLUDED.corp_other_net,
  source=EXCLUDED.source, is_partial=EXCLUDED.is_partial,
  collected_at=now()
"""
PROGRAM_SQL = """
INSERT INTO daily_program
  (trade_date, code, pgtr_buy_amt, pgtr_sell_amt, pgtr_net_amt,
   pgtr_buy_qty, pgtr_sell_qty, pgtr_net_qty, source)
VALUES %s
ON CONFLICT (trade_date, code) DO UPDATE SET
  pgtr_buy_amt=EXCLUDED.pgtr_buy_amt, pgtr_sell_amt=EXCLUDED.pgtr_sell_amt,
  pgtr_net_amt=EXCLUDED.pgtr_net_amt,
  pgtr_buy_qty=EXCLUDED.pgtr_buy_qty, pgtr_sell_qty=EXCLUDED.pgtr_sell_qty,
  pgtr_net_qty=EXCLUDED.pgtr_net_qty,
  source=EXCLUDED.source, collected_at=now()
"""

def upsert_batch(price_rows, flow_rows, program_rows=None):
    with psycopg2.connect(DB_URL) as c, c.cursor() as cur:
        if price_rows:
            execute_values(cur, PRICE_SQL, price_rows, page_size=BATCH)
        if flow_rows:
            execute_values(cur, FLOW_SQL, flow_rows, page_size=BATCH)
        if program_rows:
            execute_values(cur, PROGRAM_SQL, program_rows, page_size=BATCH)
        c.commit()

def log_result(job, status, row_count, duration_ms, message=""):
    try:
        with psycopg2.connect(DB_URL) as c, c.cursor() as cur:
            cur.execute("""
                INSERT INTO ingest_log
                  (job, trade_date, status, row_count, duration_ms, message)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (job, TARGET_DATE_ISO, status, row_count, duration_ms, message))
            c.commit()
    except Exception as ex:
        print(f"  ⚠ ingest_log 기록 실패: {ex}")

# ── 2026-12-12: 장 없는 날 저장 방지 (market_day.py 참고) ─────────────────────
# 10/5·10/9 휴장일에 전날 값이 그날 날짜로 저장된 사고 재발 방지.
NO_PRICE = False   # True면 가격(daily_price)은 저장하지 않음 — 날짜 지정 재수집인데 그 뒤로 장이 또 열린 경우

def fetch_trade_dates(token, target_ymd, today_ymd):
    """KIS 일봉(삼성전자)으로 실제 거래일 목록을 받는다. 실패하면 None."""
    t = datetime.datetime.strptime(target_ymd, "%Y%m%d")
    d1 = (t - datetime.timedelta(days=10)).strftime("%Y%m%d")
    d2 = min(today_ymd, (t + datetime.timedelta(days=10)).strftime("%Y%m%d"))
    for attempt in range(3):
        _rate.acquire()
        try:
            r = requests.get(
                f"{KIS_BASE}/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice",
                headers=kis_headers(token, "FHKST03010100"),
                params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "005930",
                        "FID_INPUT_DATE_1": d1, "FID_INPUT_DATE_2": d2,
                        "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "0"},
                timeout=15)
            d = r.json()
        except Exception:
            time.sleep(1); continue
        if r.status_code == 200 and d.get("rt_cd") == "0":
            ds = {str(x.get("stck_bsop_date", "")).strip() for x in (d.get("output2") or [])}
            ds.discard("")
            return ds or None
        time.sleep(1)
    return None

GATE_CODES = ("005930", "000660", "005380")   # 거래가 끊기지 않는 대형주

def unchanged_since_last_day(token):
    """오늘 현재가의 누적 거래량이 대형주 3개 모두 직전 저장일 거래량과 똑같으면 True(=오늘 장이 안 열림).
    종가는 저장 경로에 따라 1틱 다를 수 있어(10/5 SK하이닉스 1,842,000 vs 1,841,000) 거래량만 비교한다.
    하나라도 다르면 False, 확인 못 하면 None."""
    try:
        with psycopg2.connect(DB_URL) as c, c.cursor() as cur:
            cur.execute("""select code, volume from daily_price
                           where code = any(%s) and trade_date = (select max(trade_date) from daily_price
                                                                   where code = '005930' and trade_date < %s)""",
                        (list(GATE_CODES), TARGET_DATE_ISO))
            prev = {r[0]: int(r[1] or 0) for r in cur.fetchall()}
    except Exception as ex:
        print(f"   ⚠ 직전 저장일 조회 실패: {ex}")
        return None
    if len(prev) < len(GATE_CODES):
        return None
    for code in GATE_CODES:
        pi = fetch_price(token, code)
        if not pi:
            return None
        if safe_int(pick(pi, "acml_vol")) != prev[code]:
            return False
    return True

def market_gate(token):
    """반환: (action, reason) — market_day.decide() 참고.
    오늘 수집이면 대형주 현재가가 직전 저장일과 똑같은지로, 지난 날짜면 KIS 일봉의 거래일 목록으로 확인한다."""
    import market_day
    today_iso = _KST_NOW.strftime("%Y-%m-%d")
    if market_day.calendar_closed(TARGET_DATE_ISO):
        return market_day.decide(TARGET_DATE_ISO, today_iso, None)
    if TARGET_DATE_ISO >= today_iso:
        same = unchanged_since_last_day(token)
        if same:
            return "skip", "대형주 누적 거래량이 직전 거래일과 똑같음 — 오늘 장이 열리지 않음(임시 휴장 등)"
        return "run", "거래일 확인" if same is False else "현재가 비교 실패 — 달력 기준으로 진행"
    probe = fetch_trade_dates(token, TARGET_DATE, _KST_NOW.strftime("%Y%m%d"))
    return market_day.decide(TARGET_DATE_ISO, today_iso, probe)

# ── 2026-12-23: 전 거래일 확정값으로 고치기 ──────────────────────────────────
# 오늘 받은 일별 응답의 '전 거래일' 행은 이미 확정된 공식 값(시간외 가격 안 섞임) → 전날 저장분과 다르면 고친다.
PREV_FIX = []                        # (code, date, open, high, low, close, volume, amount, change_pct)
CLOSE_STAT = {"n": 0, "diff": 0}

def prev_fix_row(code, inv):
    pv = inv.get("_prev_row") or {}
    d, c = str(pv.get("stck_bsop_date") or "").strip(), safe_int(pv.get("stck_clpr"))
    o, h, l = (safe_int(pv.get(k)) for k in ("stck_oprc", "stck_hgpr", "stck_lwpr"))
    v, a, p2 = safe_int(pv.get("acml_vol")), safe_int(pv.get("acml_tr_pbmn")), safe_int(inv.get("_prev2_clpr"))
    if len(d) != 8 or min(c, o, h, l, v, a) <= 0:
        return None
    chg = round((c - p2) / p2 * 100, 4) if p2 > 0 else None
    return (code, f"{d[:4]}-{d[4:6]}-{d[6:]}", o, h, l, c, v, a, chg)

# 저장분과 12% 넘게 다르면(액면분할·수정주가) 건드리지 않고, 값이 같은 행은 다시 쓰지 않는다.
PREV_FIX_SQL = """
UPDATE daily_price p SET open=x.o, high=x.h, low=x.l, close=x.c, volume=x.v, trade_amount=x.a,
       change_pct=COALESCE(x.g, p.change_pct), is_partial=false, collected_at=now()
FROM (VALUES %s) AS x(code, d, o, h, l, c, v, a, g)
WHERE p.code=x.code AND p.trade_date=x.d AND p.close>0 AND abs(x.c::numeric/p.close-1)<=0.12
  AND (p.close<>x.c OR p.high<>x.h OR p.low<>x.l OR p.open<>x.o OR p.volume<x.v)
"""

def apply_prev_fix():
    if not PREV_FIX:
        return
    try:
        with psycopg2.connect(DB_URL) as c, c.cursor() as cur:
            execute_values(cur, PREV_FIX_SQL, PREV_FIX, page_size=2000,
                           template="(%s,%s::date,%s::bigint,%s::bigint,%s::bigint,%s::bigint,%s::bigint,%s::bigint,%s::numeric)")
            print(f"   전 거래일 확정값으로 고침: {cur.rowcount}종목 (확인 {len(PREV_FIX)})")
            c.commit()
    except Exception as ex:
        print(f"  ⚠ 전 거래일 확정값 반영 실패(계속 진행): {ex}")

# ── 종목 1개 수집 (워커 함수) ──────────────────────────────────────────────────
def collect_stock(token, code):
    """반환: (price_row | None, flow_row | None, program_row | None, status)"""
    try:
        pi  = fetch_price(token, code)    # _rate.acquire() 내장
        # 장중 스냅샷에서는 수급·프로그램매매를 건너뜁니다(위 SKIP_FLOW 주석 참고).
        inv = None if SKIP_FLOW else fetch_investor(token, code, TARGET_DATE)  # _rate.acquire() 내장
        prg = None if SKIP_FLOW else fetch_program(token, code, TARGET_DATE)   # _rate.acquire() 내장

        if pi is None and inv is None and prg is None:
            return None, None, None, "skip"

        # ── daily_price ────────────────────────────────────────────────
        mktcap_man = safe_int(pick(pi, "hts_avls"))
        market_cap = mktcap_man * 100_000_000   # 억원 → 원

        # 2026-12-18: 장 마감 뒤 inquire-price의 stck_prpr는 시간외 거래가
        # 섞인 현재가라 공식 종가와 다릅니다(2026-09-22~12-17 약 1.48만 행 어긋남).
        # 장중 스냅샷이 아니면 일별 투자자 응답(inv)의 일봉(stck_clpr·OHLC·
        # 거래량·거래대금)을 씁니다. 04_backfill과 같은 출처라 공식 종가와 맞고,
        # API 호출도 늘지 않습니다. inv에 그날 행이 없을 때만 예전 방식으로.
        ohlcv = (
            safe_int(pick(pi, "stck_oprc")),
            safe_int(pick(pi, "stck_hgpr")),
            safe_int(pick(pi, "stck_lwpr")),
            safe_int(pick(pi, "stck_prpr", "stck_clpr")),
            safe_int(pick(pi, "acml_vol")),
            safe_int(pick(pi, "acml_tr_pbmn")),
        )
        chg = safe_float(pick(pi, "prdy_ctrt"))
        inv_close = safe_int(pick(inv, "stck_clpr")) if inv else 0
        if not PARTIAL and inv_close > 0:
            if TARGET_DATE_ISO == _KST_NOW.strftime("%Y-%m-%d"):
                c1530 = fetch_close1530(token, code, TARGET_DATE)
                hi, lo = safe_int(pick(inv, "stck_hgpr")), safe_int(pick(inv, "stck_lwpr"))
                if c1530 > 0 and (not hi or not lo or lo <= c1530 <= hi):
                    CLOSE_STAT["n"] += 1
                    CLOSE_STAT["diff"] += c1530 != inv_close
                    inv_close = c1530
            fx = prev_fix_row(code, inv)
            if fx:
                PREV_FIX.append(fx)
            ohlcv = (
                safe_int(pick(inv, "stck_oprc")),
                safe_int(pick(inv, "stck_hgpr")),
                safe_int(pick(inv, "stck_lwpr")),
                inv_close,
                safe_int(pick(inv, "acml_vol")),
                safe_int(pick(inv, "acml_tr_pbmn")),   # 이 필드만 '원' 단위
            )
            prev_close = safe_int(inv.get("_prev_clpr"))
            if prev_close > 0:
                chg = round((inv_close - prev_close) / prev_close * 100, 4)

        price_row = (
            TARGET_DATE_ISO, code,
            *ohlcv,
            market_cap,
            safe_int(pick(pi, "lstn_stcn")),
            chg,
            "KIS",
            PARTIAL,
        ) if (pi and not NO_PRICE) else None

        # ── daily_flow ─────────────────────────────────────────────────
        # 2026-08-19 실제 응답으로 확정된 필드명. 금액은 모두 '백만원' 단위라
        # ×1,000,000 해야 원이 됩니다 (KRX 실측과 오차 0.01% 미만 확인).
        # 외국인은 등록/미등록이 나뉘며, KRX '외국인'과 같은 건 등록(frgn_reg)입니다.
        def amt(key):
            return safe_int(pick(inv, key)) * FLOW_UNIT

        flow_row = (
            TARGET_DATE_ISO, code,
            amt("frgn_reg_ntby_pbmn"),      # 외국인(등록)
            amt("orgn_ntby_tr_pbmn"),       # 기관합계
            amt("scrt_ntby_tr_pbmn"),       # 금융투자
            amt("ivtr_ntby_tr_pbmn"),       # 투신
            amt("pe_fund_ntby_tr_pbmn"),    # 사모
            amt("fund_ntby_tr_pbmn"),       # 연기금·기금
            amt("prsn_ntby_tr_pbmn"),       # 개인
            amt("etc_corp_ntby_tr_pbmn"),   # 기타법인 — 2026-08 용량정리 때 컬럼째 삭제했다가
                                             # 화면에 노출하기로 하면서 2026-08-21 복원
            # foreign_net_vol·inst_net_vol(거래량 기준 수급)은 여전히 미저장
            # (신호 엔진 미사용, 공간 절감 우선 — corp_other_net과 달리 화면에도 안 씀).
            "KIS",
            PARTIAL,
        ) if inv else None

        # ── daily_program ──────────────────────────────────────────────
        # program-trade-by-stock-daily(FHPPG04650201) 응답 필드.
        # 2026-08-26 실측으로 확정: whol_smtn_*_tr_pbmn은 이름과 달리 이미
        # '원' 단위임(investor-trade-by-stock-daily 계열의 _tr_pbmn과 달리
        # 백만원이 아님). ×FLOW_UNIT을 걸었더니 실제보다 100만 배 부풀려진
        # 값(예: 대한항공 순매수가 수백조원)이 나와서 발견 — 그대로 사용.
        def ramt(*keys):
            """원 단위 필드 → 변환 없이 그대로"""
            return safe_int(pick(prg, *keys))

        _buy  = ramt("whol_smtn_shnu_tr_pbmn")   # 매수금액
        _sell = ramt("whol_smtn_seln_tr_pbmn")   # 매도금액
        _net  = ramt("whol_smtn_ntby_tr_pbmn")   # 순매수금액
        # 순매수가 0인데 매수·매도는 존재하면 계산으로 보정
        if _net == 0 and (_buy != 0 or _sell != 0):
            _net = _buy - _sell

        program_row = (
            TARGET_DATE_ISO, code,
            _buy, _sell, _net,
            safe_int(pick(prg, "whol_smtn_shnu_vol")),
            safe_int(pick(prg, "whol_smtn_seln_vol")),
            safe_int(pick(prg, "whol_smtn_ntby_qty")),
            "KIS",
        ) if prg else None

        return price_row, flow_row, program_row, "ok"

    except Exception as ex:
        return None, None, None, f"err:{ex}"

# ── 디버그 모드 ────────────────────────────────────────────────────────────────
def run_debug():
    print(f"\n=== DEBUG 모드: {DEBUG_CODE} ({TARGET_DATE}) ===\n")
    token = get_token()

    print("[1] inquire-price (FHKST01010100) 응답:")
    pi = fetch_price(token, DEBUG_CODE)
    print(json.dumps(pi, ensure_ascii=False, indent=2) if pi else "  (데이터 없음)")

    print(f"\n[2] investor-trade-by-stock-daily (FHPTJ04160001) 응답 ({TARGET_DATE}):")
    inv = fetch_investor(token, DEBUG_CODE, TARGET_DATE)
    print(json.dumps(inv, ensure_ascii=False, indent=2) if inv else "  (데이터 없음)")

    print("""
→ 위 필드명을 보고 아래 항목이 맞는지 확인하세요:
   [price] stck_oprc / stck_hgpr / stck_lwpr / stck_prpr / acml_vol / acml_tr_pbmn
           hts_avls (시가총액, 단위 확인!) / lstn_stcn / prdy_ctrt (등락률)
   [flow]  frgn_ntby_tr_pbmn / orgn_ntby_tr_pbmn
           fnnc_invt_ntby_tr_pbmn / invt_trst_ntby_tr_pbmn
           pe_fund_ntby_tr_pbmn / pgnn_ntby_tr_pbmn / etc_corp_ntby_tr_pbmn
""")

# ── 메인 ──────────────────────────────────────────────────────────────────────
def refresh_flow_caches():
    """2026-12-11: 시장 수급 기간 합계 캐시 갱신(v_market_flow_periods). 실패해도 수집은 성공 처리 —
    캐시가 낡으면 뷰가 알아서 실시간 계산으로 돌아가므로 값이 틀리지는 않음."""
    try:
        with psycopg2.connect(DB_URL) as c, c.cursor() as cur:
            cur.execute("select refresh_market_flow_periods()")
        print("🗂  시장 수급 기간 합계 캐시 갱신")
    except Exception as e:
        print(f"⚠️ 시장 수급 기간 합계 캐시 갱신 실패(무시): {e}")


def main():
    t_start = time.time()

    print("① KIS 토큰 발급...")
    token = get_token()

    # 2026-12-12: 주말·휴장일(달력)과 KIS 일봉의 실제 거래일을 확인해 장 없는 날엔 아무것도 저장하지 않는다
    global NO_PRICE
    action, why = market_gate(token)
    print(f"   거래일 확인: {why}")
    if action == "skip":
        log_result("price", "SKIP_HOLIDAY", 0, 0, why)
        print("📅 장 없는 날 — 아무것도 저장하지 않고 끝냅니다")
        return
    NO_PRICE = (action == "no_price")

    print("② 종목 목록 조회...")
    stocks = load_stocks()
    n_total = len(stocks)
    calls_per_stock = 1 if SKIP_FLOW else 3
    est_min = (n_total * calls_per_stock / MAX_RPS) / 60
    print(f"   {n_total:,}개 종목 × API {calls_per_stock}건 → 예상 소요시간 약 {est_min:.0f}분"
          + ("  (장중 스냅샷: 수급·프로그램매매 생략)" if SKIP_FLOW else ""))

    price_rows, flow_rows, program_rows = [], [], []
    ok = skip = err = 0
    done = 0

    print(f"③ KIS API 수집 중... (워커 {WORKERS}개 / 최대 {MAX_RPS}건/초)")

    with ThreadPoolExecutor(max_workers=WORKERS) as executor:
        futures = {executor.submit(collect_stock, token, code): code for code in stocks}

        for future in as_completed(futures):
            code = futures[future]
            done += 1

            try:
                price_row, flow_row, program_row, status = future.result()
            except Exception as ex:
                err += 1
                if err <= 10:
                    print(f"   ⚠ [{code}] future 예외: {ex}")
                continue

            if status == "skip":
                skip += 1
            elif status == "ok":
                ok += 1
                if price_row:   price_rows.append(price_row)
                if flow_row:    flow_rows.append(flow_row)
                if program_row: program_rows.append(program_row)

                if len(price_rows) >= BATCH:
                    upsert_batch(price_rows, flow_rows, program_rows)
                    price_rows, flow_rows, program_rows = [], [], []
                    elapsed = int(time.time() - t_start)
                    print(f"   [{done:4d}/{n_total}] 적재중... ok={ok:,}  ({elapsed}초 경과)")
            else:
                err += 1
                if err <= 10:
                    print(f"   ⚠ [{code}] {status}")

    if price_rows or flow_rows or program_rows:
        upsert_batch(price_rows, flow_rows, program_rows)
    apply_prev_fix()
    if CLOSE_STAT["n"]:
        print(f"   오늘 종가: 15:30 단일가 사용 {CLOSE_STAT['n']}종목 (일별 응답과 달랐던 종목 {CLOSE_STAT['diff']})")

    duration_ms = int((time.time() - t_start) * 1000)

    holiday = (skip / n_total >= 0.9) if n_total else False
    err_rate = (err / n_total) if n_total else 0.0
    if holiday:
        status_str = "SKIP_HOLIDAY"
        print(f"\n📅 장 없는 날로 판단 (데이터 없음 {skip:,}/{n_total:,})")
    else:
        status_str = "SUCCESS" if err == 0 else ("FAIL" if ok == 0 else "PARTIAL")
        print(f"\n✅ 완료: 성공 {ok:,} / 스킵 {skip:,} / 오류 {err:,}  ({duration_ms//1000}초)")

    log_result("price",   status_str, ok, duration_ms, f"ok={ok} skip={skip} err={err}")
    if SKIP_FLOW:
        # 장중 스냅샷은 수급을 아예 호출하지 않았으므로 0건으로 정직하게 남긴다
        # (예전처럼 ok를 적으면 "수급도 수집됐다"고 오독하게 됨).
        log_result("flow", "SKIPPED", 0, duration_ms,
                   "장중 스냅샷 — 수급·프로그램매매 생략 (PARTIAL_WITH_FLOW=1로 복원 가능)")
    else:
        log_result("flow", status_str, ok, duration_ms, f"ok={ok} skip={skip} err={err}")
    if _PROGRAM_DEBUG is not None:
        log_result("program_debug", "INFO", 0, 0,
                    json.dumps(_PROGRAM_DEBUG, ensure_ascii=False))
    if SKIP_FLOW:
        log_result("program", "SKIPPED", 0, duration_ms, "장중 스냅샷 — 생략")
    else:
        log_result("program", status_str, len(program_rows), duration_ms, f"ok={ok} skip={skip} err={err}")

    # PARTIAL(일부 실패)은 정상 완료로 처리 — 소수의 연결 끊김은 KIS 쪽 일시적 문제.
    # FAIL(아무것도 수집 못 함)은 물론 GitHub Action 실패로 처리.
    # 2026-09-12 추가: PARTIAL이어도 오류 비율이 너무 크면(예: KIS 쪽 장애로
    # 30%가 실패) 그냥 넘어가지 않도록 임계치를 둠 — 이전엔 ok가 1건만 있어도
    # "정상 완료"로 넘어가 Notify on failure가 전혀 동작하지 않았고, 사이트는
    # 그날 후보가 조용히 불완전한 채로 나갔음. 소수 종목의 일시적 연결 끊김은
    # 여전히 실패로 안 잡음(원래 의도 유지).
    if not SKIP_FLOW:
        refresh_flow_caches()
    PARTIAL_FAIL_THRESHOLD = 0.10
    if not holiday:
        if status_str == "FAIL":
            sys.exit(1)
        if status_str == "PARTIAL" and err_rate >= PARTIAL_FAIL_THRESHOLD:
            print(f"❌ 오류 비율 {err_rate:.0%}이 임계치({PARTIAL_FAIL_THRESHOLD:.0%}) 이상이라 "
                  f"실패로 처리합니다 (성공 {ok:,} / 오류 {err:,} / 전체 {n_total:,}).")
            sys.exit(1)

# ── 진입점 ────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    if DEBUG_MODE:
        run_debug()
    else:
        main()
