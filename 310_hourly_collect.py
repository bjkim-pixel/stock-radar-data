#!/usr/bin/env python3
"""310_hourly_collect.py — 시간봉(1시간) 수집: 장 마감 후 GitHub Actions 에서 실행.
오늘(KST) 봉 중 '끝난 시간(정시+3분 경과)'인데 DB 에 없는 종목·시간만 받는다(여러 번 돌려도 안전).
14:05→9~13시, 15:05→14시, 18:05→15~17시, 20:05→18~19시 (KST).
봉 H = (H:00, (H+1):00] 분봉. 통합시세(UN) 우선, 거래량 있는 분봉이 하나도 없으면 KRX(J)(+16시 이후 NX)로 재조회.
환경변수: KIS_TOKEN, KIS_APP_KEY, KIS_APP_SECRET, SUPABASE_DB_URL / 선택: ONLY_HOURS=9,10  DATE=YYYY-MM-DD
"""
import os, sys, time, datetime, requests, psycopg2
import kis_http   # 연결 재사용·초당 제한 공유(2026-12-23)
from psycopg2.extras import execute_values

BASE = "https://openapi.koreainvestment.com:9443"
PATH = "/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice"
HOURS = list(range(9, 20)); DELAY = 180; KEEP_DAYS = 5; PACE = 0.22
KST = datetime.timezone(datetime.timedelta(hours=9))
H = {"Content-Type": "application/json; charset=utf-8", "authorization": "Bearer " + os.environ["KIS_TOKEN"],
     "appkey": os.environ["KIS_APP_KEY"], "appsecret": os.environ["KIS_APP_SECRET"], "tr_id": "FHKST03010200", "custtype": "P"}

TARGET_YMD = ""   # main()에서 수집 날짜(YYYYMMDD)로 설정

def log(*a): print(*a, flush=True)
def num(v):
    try: return float(str(v).replace(",", ""))
    except Exception: return None
def sec(t): t = str(t).zfill(6); return int(t[:2]) * 3600 + int(t[2:4]) * 60 + int(t[4:])
def hhmm(s): return "%02d%02d00" % (s // 3600, s % 3600 // 60)

def fetch(code, t, mkt):
    p = {"FID_ETC_CLS_CODE": "", "FID_COND_MRKT_DIV_CODE": mkt, "FID_INPUT_ISCD": code, "FID_INPUT_HOUR_1": hhmm(t), "FID_PW_DATA_INCU_YN": "N"}
    for k in range(4):
        time.sleep(PACE)
        try: r = requests.get(BASE + PATH, headers=H, params=p, timeout=15); j = r.json()
        except Exception as e: time.sleep(1.5); continue
        if r.status_code == 200 and j.get("rt_cd") == "0":
            out = []
            for x in j.get("output2") or []:
                # 2026-12-12: 장 없는 날 실행하면 KIS가 마지막 거래일 분봉을 돌려준다 → 날짜가 다른 분봉은 버림
                bd = str(x.get("stck_bsop_date") or "").strip()
                if bd and TARGET_YMD and bd != TARGET_YMD: continue
                c = num(x.get("stck_prpr"))
                if c and c > 0: out.append((sec(x.get("stck_cntg_hour")), num(x.get("stck_oprc")), num(x.get("stck_hgpr")), num(x.get("stck_lwpr")), c, num(x.get("cntg_vol")) or 0))
            return out
        if "초당" in str(j.get("msg1", "")) or j.get("msg_cd") == "EGW00201" or r.status_code == 429: time.sleep(1.2); continue
        return None
    return None

def merge(lists):
    m = {}
    for L in lists:
        for t, o, h, l, c, v in L:
            if t in m: a = m[t]; m[t] = (t, a[1], max(a[2] or 0, h or 0), min(a[3] or 1e18, l or 1e18), a[4], a[5] + v)
            else: m[t] = (t, o, h, l, c, v)
    return sorted(m.values())

def bar(rows, hour):
    lo, hi = hour * 3600, (hour + 1) * 3600
    r = [x for x in rows if lo < x[0] <= hi and x[5] > 0]
    if not r: return None
    return (r[0][1] or r[0][4], max(x[2] or x[4] for x in r), min(x[3] or x[4] for x in r), r[-1][4], int(sum(x[5] for x in r)), round(sum(x[5] * x[4] for x in r)))

@kis_http.memo
def bar_for(code, hour):
    ends = ((hour + 1) * 3600, hour * 3600 + 1800)
    for mk in (["UN"], ["J"] + (["NX"] if hour >= 15 else [])):
        lists = []
        for t in ends:
            for m in mk:
                r = fetch(code, t, m)
                if r is None and m == "UN": break
                if r is not None: lists.append(r)
        if lists:
            b = bar(merge(lists), hour)
            if b: return b, ("UN" if mk == ["UN"] else "+".join(mk))
    return None, None

def main():
    global TARGET_YMD
    now = datetime.datetime.now(KST); date = os.environ.get("DATE") or now.strftime("%Y-%m-%d")
    # 2026-12-12: 12/12(토) 수동 실행이 금요일 값을 토요일 날짜로 1,788건 저장한 사고 재발 방지 — 주말·휴장일엔 수동 실행도 저장하지 않음
    import market_day
    why = market_day.calendar_closed(date)
    if why: log(f"{why} — 수집하지 않음"); return
    TARGET_YMD = date.replace("-", "")
    nowsec = now.hour * 3600 + now.minute * 60 + now.second if date == now.strftime("%Y-%m-%d") else 99 * 3600
    only = [int(x) for x in os.environ.get("ONLY_HOURS", "").split(",") if x.strip()]
    due = [h for h in (only or HOURS) if nowsec >= (h + 1) * 3600 + DELAY]
    if not due: log("수집할 시간 없음"); return
    kis_http.require()
    db = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cu = db.cursor()
    cu.execute("select code from stocks where security_type='STOCK' and is_active=true order by code"); codes = [r[0] for r in cu.fetchall()]
    pri = set()
    cu.execute("select code from paper_positions where qty>0"); pri |= {r[0] for r in cu.fetchall()}
    cu.execute("select distinct code from paper_orders where created_at >= %s::date", (date,)); pri |= {r[0] for r in cu.fetchall()}
    codes.sort(key=lambda c: (c not in pri, c))
    for hour in due:
        cu.execute("select code from intraday_hourly where trade_date=%s and hour=%s", (date, hour)); have = {r[0] for r in cu.fetchall()}
        todo = [c for c in codes if c not in have]; buf = []; ok = fail = empty = 0
        for code in kis_http.ahead(todo, lambda c: bar_for(c, hour), workers=8):
            try: b, src = bar_for(code, hour)
            except Exception as e: b, src = None, None; fail += 1; continue
            if not b: empty += 1; continue
            ok += 1; buf.append((date, code, hour) + b + (src,))
            if len(buf) >= 200: flush(cu, db, buf); buf = []
        flush(cu, db, buf)
        log(f"{date} {hour}시 봉: 저장 {ok} · 거래없음 {empty} · 실패 {fail} / 대상 {len(todo)}(이미 {len(have)})")
    if pri:
        cu.execute("update intraday_hourly set keep=true where trade_date=%s and code = any(%s)", (date, list(pri)))
    cu.execute("select distinct trade_date from intraday_hourly order by 1 desc"); ds = [r[0] for r in cu.fetchall()]
    if False and len(ds) >= KEEP_DAYS:   # 2026-12-06: 시간대별 가격은 계속 저장(삭제 안 함)
        cu.execute("delete from intraday_hourly where trade_date < %s and keep=false", (ds[KEEP_DAYS - 1],)); log("보관 정리", ds[KEEP_DAYS - 1], "이전 삭제", cu.rowcount)
    db.commit()

def flush(cu, db, buf):
    if not buf: return
    execute_values(cu, "insert into intraday_hourly (trade_date,code,hour,open,high,low,close,volume,amount,src) values %s "
                       "on conflict (trade_date,code,hour) do update set open=excluded.open,high=excluded.high,low=excluded.low,close=excluded.close,volume=excluded.volume,amount=excluded.amount,src=excluded.src,collected_at=now()", buf)
    db.commit()

if __name__ == "__main__": main()
