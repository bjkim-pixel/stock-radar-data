# -*- coding: utf-8 -*-
"""수집 스크립트 공용 HTTP 부품 (2026-12-23) — `import kis_http` 한 줄이면 requests.get 이 아래처럼 바뀝니다.
왜: 깃허브 러너(미국)에서 호출마다 새로 연결하면 왕복 4번(약 1초/건). 연결을 재사용하면 왕복 1번.
 ① 연결 재사용(keep-alive) + 여러 스레드가 함께 쓰는 연결 풀. 쿠키는 저장하지 않음(예전처럼 매 호출 독립).
 ② KIS·DART 초당 호출 제한을 스레드 전체가 함께 지킴. KIS 한도(앱키당 초당 20건)는 릴레이 서버(최대 5건/초)와 나눠 쓰므로
    평일 08:00~15:40 KST 는 8건/초, 그 밖은 10건/초. KIS_RPS 환경변수로 바꿀 수 있음.
 ③ KIS '초당 거래건수 초과'(EGW00201)는 1초 쉬고 다시 시도(최대 3번).
 ④ KIS 에 아예 접속이 안 되는 러너면(12/22 저녁 130분 헛돈 원인, 12/24 73분 헛돈 원인): ConnectTimeout·ConnectionError(연결 자체 불가)가 연속 K회(기본 5,
    KIS_CONNECT_ABORT_AFTER 로 조정)면 남은 종목을 기다리지 않고 바로 중단하고 종료코드 3으로 알림 → 10분 뒤 kis_retry.yml 이 새 러너에서 실패한 작업만 다시 돌림.
    ReadTimeout·HTTP 응답(4xx·5xx·업무 오류·데이터 없음 포함)은 연결 실패로 세지 않으며, 응답을 받으면 연속 횟수를 0으로 되돌림.
    그 밖의 실패가 10번 연속이면(DOWN_AFTER) 이후 호출은 바로 실패 처리(1분마다 다시 확인)하고, 끝날 때 종료코드 3으로 알림.
 ⑤ ahead()+memo: 다음 종목들을 몇 개 스레드로 미리 받아 두고, 원래 순서대로 처리하는 루프는 그대로 둠(DB 저장은 한 스레드).
"""
import atexit, collections, datetime, functools, os, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import DefaultCookiePolicy
from urllib.parse import urlsplit
import requests
from requests.adapters import HTTPAdapter

KIS = "openapi.koreainvestment.com"; DART = "opendart.fss.or.kr"
DOWN_AFTER, PROBE_SEC = 10, 60
CONNECT_ABORT_AFTER = 5   # 연속 '연결 자체 불가'(ConnectTimeout·ConnectionError) 실패가 이 횟수에 닿으면 바로 중단 — KIS_CONNECT_ABORT_AFTER 환경변수로 조정
_orig_get = requests.get
_ses = requests.Session()
_ses.cookies.set_policy(DefaultCookiePolicy(allowed_domains=[]))
_ses.mount("https://", HTTPAdapter(pool_connections=20, pool_maxsize=16))
_ses.mount("http://", HTTPAdapter(pool_connections=5, pool_maxsize=8))

def kis_rps(now=None):
    v = os.environ.get("KIS_RPS")
    if v: return float(v)
    k = now or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    return 8.0 if k.isoweekday() <= 5 and 480 <= k.hour * 60 + k.minute < 940 else 10.0

class _Rate:
    """차례 시각을 미리 예약하는 방식 — 스레드가 몰려도 간격이 지켜짐"""
    def __init__(self, rps): self.rps, self.lock, self.next = rps, threading.Lock(), 0.0
    def wait(self):
        gap = 1.0 / (self.rps() if callable(self.rps) else self.rps)
        with self.lock:
            t = max(time.monotonic(), self.next); self.next = t + gap
        d = t - time.monotonic()
        if d > 0: time.sleep(d)
_rate = {KIS: _Rate(kis_rps), DART: _Rate(8.0)}

_st = {"fail": 0, "conn_fail": 0, "aborting": False, "probe": 0.0, "calls": 0}; _stl = threading.Lock()
def kis_down(): return _st["fail"] >= DOWN_AFTER

def connect_abort_after():
    """연속 연결 실패 임계치 — 기본 5, KIS_CONNECT_ABORT_AFTER 환경변수로 조정"""
    try: return max(1, int(os.environ.get("KIS_CONNECT_ABORT_AFTER") or CONNECT_ABORT_AFTER))
    except ValueError: return CONNECT_ABORT_AFTER

def _die(code):
    sys.stdout.flush(); sys.stderr.flush(); os._exit(code)

def _connect_failed(ex):
    """연결 자체가 안 되는 실패(ConnectTimeout·ConnectionError)만 연속 횟수에 더한다 — ReadTimeout 은 연결이 된 것이라 세지 않음.
    연속 K회에 닿으면 이 러너에서는 KIS 에 접속할 수 없다고 보고 조기 중단한다(이미 적재한 배치는 그대로 남기고 종료코드 3 → kis_retry.yml 이 10분 뒤 새 러너에서 재시도)."""
    if not isinstance(ex, requests.exceptions.ConnectionError): return   # ConnectTimeout 은 ConnectionError 하위 클래스, ReadTimeout 은 아님
    k = connect_abort_after()
    with _stl:
        _st["conn_fail"] += 1
        n = _st["conn_fail"]
        fire = n >= k and not _st["aborting"]
        if fire: _st["aborting"] = True   # 여러 스레드가 동시에 닿아도 한 번만 알림·요청
    if not fire: return
    print(f"::error::KIS 연결 실패 {n}회 연속({type(ex).__name__}) — 이 러너에서 KIS 에 접속할 수 없어 남은 종목은 기다리지 않고 조기 중단합니다(종료코드 3)", flush=True)
    ask_retry()   # 10분 뒤 새 러너에서 실패한 작업만 다시 실행(kis_retry.yml)
    _die(3)

def _corp_cache(url, kw):
    """DART corpCode.xml(회사 번호표)은 받는 데만 약 4분 — DART_CACHE 폴더가 지정돼 있으면 한 번 받은 파일을 다시 씀"""
    d = os.environ.get("DART_CACHE")
    if not d or not url.endswith("/corpCode.xml"): return None
    p = os.path.join(d, "corpCode.zip")
    if not os.path.exists(p):
        r = _ses.get(url, **kw)
        if r.status_code != 200 or r.content[:2] != b"PK": return r
        os.makedirs(d, exist_ok=True)
        with open(p + ".tmp", "wb") as f: f.write(r.content)
        os.replace(p + ".tmp", p); return r
    r = requests.models.Response(); r.status_code = 200; r.url = url
    with open(p, "rb") as f: r._content = f.read()
    return r

def get(url, params=None, **kw):
    if params is not None: kw["params"] = params
    host = urlsplit(url).hostname or ""
    c = _corp_cache(url, kw)
    if c is not None: return c
    rate = _rate.get(host)
    if host != KIS:
        if rate: rate.wait()
        return _ses.get(url, **kw)
    if kis_down():
        with _stl:
            ok = time.monotonic() >= _st["probe"]
            if ok: _st["probe"] = time.monotonic() + PROBE_SEC   # 1분에 한 번만 실제로 찔러봄
        if not ok: raise requests.exceptions.ConnectionError("KIS 접속 불가(이 러너) — 바로 실패 처리")
    if isinstance(kw.get("timeout"), (int, float)): kw["timeout"] = (8, kw["timeout"])   # 연결은 8초면 충분
    for a in range(4):
        rate.wait()
        try: r = _ses.get(url, **kw)
        except requests.exceptions.RequestException as ex:
            _connect_failed(ex)
            with _stl:
                _st["fail"] += 1
                if _st["fail"] == DOWN_AFTER:
                    _st["probe"] = time.monotonic() + PROBE_SEC; print(f"::warning::KIS 접속이 {DOWN_AFTER}번 연속 실패 — 이후 호출은 바로 실패 처리(1분마다 다시 확인)", flush=True)
            raise
        with _stl: _st["fail"] = 0; _st["conn_fail"] = 0; _st["calls"] += 1   # 응답을 받았으면 연결은 살아 있음 → 연속 연결 실패 0
        if a < 3 and (b"EGW00201" in r.content[:400] or r.status_code == 429): time.sleep(1.0); continue
        return r

def ask_retry():
    """접속이 안 된 건 이 러너(인터넷 주소) 탓인 경우가 많음 → 10분 뒤 새 러너에서 실패한 작업만 다시 돌리도록 kis_retry.yml 을 부름(최대 2번).
    깃허브 토큰이 없는 단계에서도 되도록 DB의 gh_dispatch(432_gh_dispatch.sql)로 부름. 실패해도 저녁 안전망이 있음."""
    run, att, db = os.environ.get("GITHUB_RUN_ID"), int(os.environ.get("GITHUB_RUN_ATTEMPT") or 1), os.environ.get("SUPABASE_DB_URL")
    if not run or not db or att > 2: return False
    try:
        import json, psycopg2
        con = psycopg2.connect(db, connect_timeout=15); con.autocommit = True
        con.cursor().execute("select public.gh_dispatch('kis_retry.yml', %s::jsonb)", (json.dumps({"run_id": run}),)); con.close()
        print("::notice::약 10분 뒤 실패한 작업만 자동으로 다시 돌립니다(kis_retry)", flush=True); return True
    except Exception as e:
        print(f"::warning::자동 재시도 요청 실패 — 저녁 안전망에 맡김({str(e)[:100]})", flush=True); return False

def require():
    """KIS 가 없으면 할 일이 없는 스크립트의 첫머리에서 부름 — 접속 안 되는 러너면 1분 안에 끝냄"""
    for i in range(3):
        try: _ses.get(f"https://{KIS}:9443/", timeout=(8, 10)); return
        except requests.exceptions.RequestException as e: err = e; time.sleep(5)
    print(f"::error::이 러너에서 KIS 에 접속할 수 없음 — 중단({str(err)[:120]})", flush=True); ask_retry(); sys.exit(3)

# ── 미리 받기 ─────────────────────────────────────────
_tl = threading.local()
def memo(fn):
    """미리 받기 스레드에서 부르면 결과를 넣어 두고, 본 루프에서 같은 인자로 부르면 그 결과를 한 번 꺼내 씀(없으면 평소처럼 호출)"""
    @functools.wraps(fn)
    def w(*a, **k):
        key = (fn.__name__, repr(a), repr(sorted(k.items())))
        box = getattr(_tl, "box", None)
        if box is not None:
            v = fn(*a, **k); box[key] = v; return v
        cur = _cur.get("box")
        return cur.pop(key) if cur and key in cur else fn(*a, **k)
    return w
_cur = {}
def ahead(items, pre, workers=6, depth=None):
    """for x in ahead(목록, 미리받기함수): — 뒤 depth 개를 미리 받아 두면서 원래 순서대로 하나씩 내줌"""
    def job(x):
        _tl.box = {}
        try: pre(x)
        except BaseException: pass     # 실패는 본 루프가 직접 다시 불러 처리
        finally: box, _tl.box = _tl.box, None
        return box
    ex = ThreadPoolExecutor(workers); q = collections.deque(); it = iter(items); depth = depth or workers * 3
    try:
        done = False
        while True:
            while not done and len(q) < depth:
                try: x = next(it)
                except StopIteration: done = True; break
                q.append((x, ex.submit(job, x)))
            if not q: return
            x, f = q.popleft(); _cur["box"] = f.result()
            yield x
    finally:
        _cur.clear(); ex.shutdown(wait=False, cancel_futures=True)

def _bye():
    if kis_down():
        print("::error::KIS 접속이 끊긴 채로 끝남 — 실패로 표시(10분 뒤 자동 재시도, 그래도 안 되면 저녁 안전망)", flush=True); ask_retry(); sys.stdout.flush(); sys.stderr.flush(); os._exit(3)
atexit.register(_bye)
requests.get = get
