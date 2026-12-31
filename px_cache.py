# -*- coding: utf-8 -*-
"""큰 조회(주가 전체 이력 등)를 날짜별로 캐시해서, DB에서는 바뀐 날짜만 다시 받는 도우미.

왜: 자동 작업 5개(06_portfolio·91_smart_money·135_smx_state·145/147_sw_engine·168_market_regime)가
돌 때마다 daily_price 14만 줄을 통째로 내려받아 Supabase 무료 전송량(월 5GB)을 넘겼습니다(2026-12).

어떻게:
 1) DB에서 그 조회 결과의 "날짜별 지문"만 받습니다(날짜·줄 수·md5, 약 330줄 ≈ 15KB).
    지문은 DB가 원래 조회 결과 전체로 계산하므로, 과거 날짜가 고쳐져도(수정주가·재수집) 그 날짜의 지문이 바뀝니다.
 2) 캐시(.px_cache/, GitHub Actions 캐시로 실행 사이에 보관)와 지문이 다른 날짜만 다시 받습니다.
    보통은 오늘(장중 잠정치)과 어제 정도만 바뀌므로 1MB 안팎만 받습니다.
 3) 결과는 원래 조회(cur.execute(sql); cur.fetchall())와 똑같은 줄들입니다(순서는 sort_key로 맞춤).

안전장치:
 - 캐시가 없거나, 조회문이 바뀌었거나, 캐시 처리 중 어떤 오류가 나도 원래 조회를 그대로 실행합니다(결과가 틀릴 일 없음).
 - PX_CACHE=0 이면 캐시를 쓰지 않습니다.
 - 검증: 캐시로 맞춘 결과(바뀐 날짜만 받은 경우)는 AUTO_VERIFY_UNTIL(한국 날짜)까지 원래 조회도 함께 실행해 비교합니다.
   PX_CACHE_VERIFY=1 이면 날짜와 상관없이 비교합니다. 다르면 경고를 남기고 원래 조회 결과를 쓰며 캐시를 지웁니다(작업은 멈추지 않음).
 - 캐시 파일은 JSON(gzip)이라 실행 코드가 들어갈 수 없습니다(pickle 미사용).
"""
import os, json, gzip, hashlib, datetime, decimal, time, sys

CACHE_DIR = os.environ.get("PX_CACHE_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".px_cache")
FORMAT = 1
# 바뀐 날짜가 이 비율을 넘으면 날짜 목록 조회 대신 전체를 한 번에 받음(어차피 거의 다 받는 경우)
FULL_RATIO = 0.5
# 처음 하루 남짓은 캐시 결과를 원래 조회와 자동 비교(이 날짜가 지나면 비교 안 함 → 전송량 절감 그대로)
AUTO_VERIFY_UNTIL = os.environ.get("PX_CACHE_VERIFY_UNTIL") or "2026-12-18"   # 작업별로 첫 증분 회차만 비교하고 싶으면 워크플로에서 PX_CACHE_VERIFY_UNTIL 지정
_last_incremental = False


def _log(msg):
    print(f"[px_cache] {msg}", file=sys.stderr, flush=True)


def _enabled():
    return os.environ.get("PX_CACHE", "1") != "0"


def _sig(sql, params, date_col):
    raw = json.dumps([FORMAT, " ".join(sql.split()), repr(tuple(params or ())), date_col], ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


# ---- 값 ↔ JSON (date·Decimal·datetime 은 문자열로, 열마다 종류 기록) ----
def _kind(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, datetime.datetime):
        return "T"
    if isinstance(v, datetime.date):
        return "D"
    if isinstance(v, decimal.Decimal):
        return "N"
    return None


def _kinds(rows, ncol, kinds=None):
    kinds = list(kinds) if kinds else [None] * ncol
    for r in rows:
        if all(k is not None for k in kinds):
            break
        for i in range(ncol):
            if kinds[i] is None:
                kinds[i] = _kind(r[i])
    return kinds


def _decode(kinds, rows):
    conv = []
    for i, k in enumerate(kinds):
        if k == "D":
            conv.append((i, datetime.date.fromisoformat))
        elif k == "T":
            conv.append((i, datetime.datetime.fromisoformat))
        elif k == "N":
            conv.append((i, decimal.Decimal))
    if not conv:
        return [tuple(r) for r in rows]
    out = []
    for r in rows:
        for i, f in conv:
            v = r[i]
            if v is not None:
                r[i] = f(v)
        out.append(tuple(r))
    return out


def _path(key):
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
    return os.path.join(CACHE_DIR, f"{safe}.json.gz")


def _load(key, sig):
    p = _path(key)
    if not os.path.exists(p):
        return None
    try:
        with gzip.open(p, "rt", encoding="utf-8") as f:
            c = json.load(f)
        if c.get("format") != FORMAT or c.get("sig") != sig:
            _log(f"{key}: 조회문이 바뀌어 캐시를 버림")
            return None
        return c
    except Exception as e:  # 깨진 캐시는 버리고 처음부터
        _log(f"{key}: 캐시 읽기 실패({e}) — 처음부터 받음")
        return None


def _save(key, c):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        p = _path(key)
        tmp = p + ".tmp"
        with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=6) as f:
            json.dump(c, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, p)
    except Exception as e:
        _log(f"{key}: 캐시 저장 실패({e}) — 다음 실행은 전체를 받음")


def _plain(cur, sql, params):
    cur.execute(sql, params)
    cols = [d[0] for d in cur.description]
    return cols, cur.fetchall()


def _cached(cur, key, sql, params, date_col, sort_key):
    t0 = time.time()
    sig = _sig(sql, params, date_col)
    cache = _load(key, sig)

    # 1) 날짜별 지문(원래 조회 결과 전체를 DB 안에서 날짜별로 묶어 md5)
    fp_sql = (f"select t.{date_col}::text as d, count(*) as n, "
              f"md5(string_agg(t::text, chr(1) order by t::text)) as h "
              f"from ({sql}) t group by 1")
    cur.execute(fp_sql, params)
    server = {d: [n, h] for d, n, h in cur.fetchall()}

    have = cache["dates"] if cache else {}
    changed = sorted(d for d, nh in server.items() if have.get(d, {}).get("fp") != nh)

    global _last_incremental
    _last_incremental = False
    if cache is None or len(changed) > len(server) * FULL_RATIO:
        cols, rows = _plain(cur, sql, params)
        why = "캐시 없음" if cache is None else f"바뀐 날짜 {len(changed)}개"
        _log(f"{key}: 전체 받음({why}) {len(rows):,}줄")
        di = cols.index(date_col)
        kinds = _kinds(rows, len(cols))
        by = {}
        for r in rows:
            by.setdefault(r[di].isoformat(), []).append(r)
        dates = {d: {"fp": server.get(d), "rows": _encode_with(kinds, rs)} for d, rs in by.items()}
        new = {"format": FORMAT, "sig": sig, "cols": cols, "kinds": kinds, "dates": dates,
               "full_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
        _save(key, new)
        out = rows
    else:
        cols = cache["cols"]
        kinds = cache["kinds"]
        fresh = {}
        nrows = 0
        if changed:
            q = f"select * from ({sql}) t where t.{date_col} = any(%s::date[])"
            cur.execute(q, tuple(params or ()) + (changed,))
            got_cols = [d[0] for d in cur.description]
            if got_cols != cols:
                raise RuntimeError(f"열 이름이 캐시와 다름: {got_cols} != {cols}")
            di = cols.index(date_col)
            for r in cur.fetchall():
                fresh.setdefault(r[di].isoformat(), []).append(r)
                nrows += 1
        # 새로 받은 줄에서 종류(날짜·숫자)가 새로 정해지는 열이 있으면 반영
        kinds = _kinds([r for rs in fresh.values() for r in rs], len(cols), kinds)
        dates = {}
        out = []
        for d in server:
            if d in fresh or d in changed:
                rs = fresh.get(d, [])
                dates[d] = {"fp": server[d], "rows": _encode_with(kinds, rs)}
                out.extend(rs)
            else:
                ent = have[d]
                dates[d] = ent
                out.extend(_decode(kinds, [list(r) for r in ent["rows"]]))
        gone = len(set(have) - set(server))
        _log(f"{key}: 바뀐 날짜 {len(changed)}개만 받음({nrows:,}줄), 캐시 {len(server) - len(changed)}개 날짜 재사용"
             + (f", 없어진 날짜 {gone}개 뺌" if gone else ""))
        cache.update({"kinds": kinds, "dates": dates})
        _save(key, cache)
        _last_incremental = True

    if sort_key is not None:
        out = sorted(out, key=sort_key)
    _log(f"{key}: {len(out):,}줄 준비({time.time() - t0:.1f}초)")
    return cols, out


def _encode_with(kinds, rows):
    out = []
    for r in rows:
        row = list(r)
        for i, k in enumerate(kinds):
            v = row[i]
            if k is None or v is None:
                continue
            row[i] = v.isoformat() if k in ("D", "T") else str(v)
        out.append(row)
    return out


def _norm(rows):
    # None 이 섞여도 비교되도록 값마다 (종류, repr) 로 바꿔 정렬
    return sorted(tuple((type(v).__name__, repr(v)) for v in r) for r in rows)


def _verify_on():
    if os.environ.get("PX_CACHE_VERIFY") == "1":
        return True
    kst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()
    return _last_incremental and kst <= AUTO_VERIFY_UNTIL


def fetch_rows(cur, key, sql, params=None, date_col="trade_date", sort_key=None):
    """원래의 `cur.execute(sql, params); cur.fetchall()` 대신 쓰는 함수. (열 이름 목록, 줄 목록)을 돌려줌.

    key      : 캐시 파일 이름(조회마다 다르게)
    date_col : 결과에 있는 날짜 열 이름(별칭을 썼으면 별칭, 예: 'd')
    sort_key : 원래 조회의 ORDER BY 를 대신할 정렬 함수(필요할 때만). 없으면 날짜별로 모은 순서.
    """
    params = tuple(params or ())
    if not _enabled():
        return _plain(cur, sql, params)
    # 트랜잭션 안(autocommit 아님)이면 savepoint 로 감싸서, 캐시 쪽 오류가 앞서 한 일을 되돌리지 않게
    sp = not getattr(cur.connection, "autocommit", True)
    try:
        if sp:
            cur.execute("savepoint px_cache")
        cols, rows = _cached(cur, key, sql, params, date_col, sort_key)
        if sp:
            cur.execute("release savepoint px_cache")
    except Exception as e:
        _log(f"{key}: 캐시 처리 실패({type(e).__name__}: {e}) — 원래 조회로 받음")
        if sp:
            try:
                cur.execute("rollback to savepoint px_cache")
            except Exception:
                pass
        cols, rows = _plain(cur, sql, params)
        if sort_key is not None:
            rows = sorted(rows, key=sort_key)
        return cols, rows
    if _verify_on():
        pc, pr = _plain(cur, sql, params)
        if pc != cols or _norm(pr) != _norm(rows):
            _log(f"{key}: ⚠ 검증 실패 — 캐시 결과가 원래 조회와 다름({len(rows):,} vs {len(pr):,}줄). "
                 f"원래 조회 결과를 쓰고 캐시를 지움")
            try:
                os.remove(_path(key))
            except OSError:
                pass
            if sort_key is not None:
                pr = sorted(pr, key=sort_key)
            return pc, pr
        _log(f"{key}: 검증 통과 — 원래 조회와 같음({len(pr):,}줄)")
    return cols, rows


def read_df(conn, key, sql, params=None, date_col="trade_date"):
    """pd.read_sql(sql, conn, params=...) 대신. 결과 DataFrame 이 같도록 coerce_float=True 로 만듦."""
    import pandas as pd
    cur = conn.cursor()
    try:
        cols, rows = fetch_rows(cur, key, sql, params, date_col)
    finally:
        cur.close()
    return pd.DataFrame.from_records(rows, columns=cols, coerce_float=True)


# ---------------------------------------------------------------------------
# 날짜 열이 없는 작은 참조표(stocks·v_stock_sector·etf_holdings 등)용: 결과 전체를 한 지문으로 비교한다.
#   지문이 같으면 DB에서 행을 받지 않고 저장본을 그대로 돌려준다(2026-12-31, 전송량 절감).
#   지문은 DB 안에서 결과 전체로 계산하므로 표가 바뀌면(종목 추가·업종 변경) 지문이 달라져 다시 받는다.
#   캐시를 쓸 수 없거나 오류가 나면 원래 조회(cur.execute(sql, params); cur.fetchall())와 똑같이 실행한다.
# ---------------------------------------------------------------------------
def _static_fp(cur, sql, params):
    cur.execute(f"select count(*), md5(coalesce(string_agg(t::text, chr(1) order by t::text), '')) from ({sql}) t", params)
    n, h = cur.fetchone()
    return [int(n), h]


def fetch_static(cur, key, sql, params=None, sort_key=None):
    """원래의 `cur.execute(sql, params); cur.fetchall()` 대신 쓰는 참조표 캐시. (열 이름 목록, 줄 목록)을 돌려줌."""
    params = tuple(params or ())
    if not _enabled():
        return _plain(cur, sql, params)
    sp = not getattr(cur.connection, "autocommit", True)
    try:
        if sp:
            cur.execute("savepoint px_cache")
        sig = _sig(sql, params, "-")
        cache = _load(key, sig)
        fp = _static_fp(cur, sql, params)
        if cache is not None and cache.get("fp") == fp:
            kinds = cache["kinds"]
            rows = _decode(kinds, [list(r) for r in cache["rows"]])
            if sp:
                cur.execute("release savepoint px_cache")
            if sort_key is not None:
                rows = sorted(rows, key=sort_key)
            _log(f"{key}: 참조표 그대로 재사용({len(rows):,}줄)")
            return cache["cols"], rows
        cols, rows = _plain(cur, sql, params)
        kinds = _kinds(rows, len(cols))
        _save(key, {"format": FORMAT, "sig": sig, "fp": fp, "cols": cols, "kinds": kinds, "rows": _encode_with(kinds, rows)})
        if sp:
            cur.execute("release savepoint px_cache")
        if sort_key is not None:
            rows = sorted(rows, key=sort_key)
        _log(f"{key}: 참조표 받아 저장({len(rows):,}줄)")
        return cols, rows
    except Exception as e:
        _log(f"{key}: 참조표 캐시 실패({type(e).__name__}: {e}) — 원래 조회로 받음")
        if sp:
            try:
                cur.execute("rollback to savepoint px_cache")
            except Exception:
                pass
        cols, rows = _plain(cur, sql, params)
        if sort_key is not None:
            rows = sorted(rows, key=sort_key)
        return cols, rows
