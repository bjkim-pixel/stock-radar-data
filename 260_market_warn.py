# -*- coding: utf-8 -*-
"""KIS 현재가 조회로 DB 종목의 시장경보(주의·경고·위험)·단기과열·VI·거래정지 상태를 수집 → market_warn 업서트(오늘 기준 1행/종목).
사용: python 260_market_warn.py [종목수 제한]   (하루 1회 또는 수동 실행)"""
import os, sys, time, json, datetime as dt, importlib, requests, psycopg2
import kis_http   # 연결 재사용·초당 제한 공유(2026-12-23)
from psycopg2.extras import execute_values, Json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import warn_forecast as WF
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
KEY, SEC = os.environ["KIS_APP_KEY"], os.environ["KIS_APP_SECRET"]
tok = importlib.import_module("72_kis_token").get_token_cached()
BASE = "https://openapi.koreainvestment.com:9443"
HERE = os.path.dirname(os.path.abspath(__file__))
HOL = WF.load_holidays(os.path.join(HERE, ".github", "holidays.txt"))
def num(v):
    try: return float(str(v).replace(",", "").strip())
    except Exception: return None
@kis_http.memo
def fetch(code):
    time.sleep(0.12)
    for _ in range(3):
        try:
            r = requests.get(BASE + "/uapi/domestic-stock/v1/quotations/inquire-price",
                params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code}, timeout=15,
                headers={"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {tok}", "appkey": KEY, "appsecret": SEC, "tr_id": "FHKST01010100", "custtype": "P"})
            j = r.json()
            if j.get("rt_cd") == "0": return j.get("output") or {}
            if "초당" in str(j.get("msg1", "")): time.sleep(1); continue
            raise RuntimeError(str(j.get("msg1")))
        except RuntimeError: raise
        except Exception: time.sleep(1)
    raise RuntimeError("요청 실패")
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
cur.execute(open(os.path.join(HERE, "260_market_warn.sql"), encoding="utf-8").read())
cur.execute("select code,name from stocks where is_active and security_type in ('STOCK','PREF') order by code")
stocks = cur.fetchall()
if LIMIT: stocks = stocks[:LIMIT]
cur.execute("select max(trade_date) from daily_price"); last = cur.fetchone()[0]
snap = last   # 마지막 거래일 기준(주말에 수동 실행해도 그 거래일 값으로 덮어씀)
cur.execute("select code,warn_cls,since,since_known from market_warn where snap_date<%s and snap_date=(select max(snap_date) from market_warn where snap_date<%s)", (snap, snap))
prev = {r[0]: r[1:] for r in cur.fetchall()}
cur.execute("select count(*) from market_warn"); first_run = cur.fetchone()[0] == 0
print(f"대상 {len(stocks)}종목 · 기준일 {snap} · 첫 수집 {first_run}", flush=True)
out, fails, raw0 = [], [], None
kis_http.require()
for i, (code, name) in enumerate(kis_http.ahead(stocks, lambda r: fetch(r[0])), 1):
    try:
        o = fetch(code)
        if raw0 is None: raw0 = {k: o.get(k) for k in ("mrkt_warn_cls_code", "short_over_yn", "iscd_stat_cls_code", "invt_caful_yn", "temp_stop_yn", "vi_cls_code", "ovtm_vi_cls_code", "mang_issu_cls_code", "sltr_yn")}
        w = o.get("mrkt_warn_cls_code") or "00"
        out.append(dict(code=code, name=name, warn=w, so=(o.get("short_over_yn") == "Y"), vi=o.get("vi_cls_code"), stat=o.get("iscd_stat_cls_code"),
                        halted=(o.get("temp_stop_yn") == "Y"), caut=(o.get("invt_caful_yn") == "Y"), price=num(o.get("stck_prpr")), chg=num(o.get("prdy_ctrt"))))
    except Exception as e:
        fails.append(code); print("FAIL", code, e, flush=True)
    if i % 100 == 0: print(f"{i}/{len(stocks)}", flush=True)
flag = [r for r in out if r["warn"] != "00" or r["so"] or r["halted"] or r["stat"] in ("51", "58", "59")]
# 상태가 있는 종목: 종가 이력으로 예상 계산 / 전체: 단기과열 근접도(가격 비율이 높은 것만 저장)
hist = {}
cur.execute("select code,trade_date,close,high,low,volume from daily_price where trade_date>=%s and code=any(%s) order by code,trade_date",
            (snap - dt.timedelta(days=90), [r["code"] for r in out]))
for c, d, cl, hi, lo, vo in cur.fetchall():
    if d.weekday() >= 5: continue    # 주말 중복 행 무시
    hist.setdefault(c, []).append((d, float(cl or 0), float(hi or 0), float(lo or 0), float(vo or 0)))
rows = []
for r in out:
    h = hist.get(r["code"], [])
    closes = [x[1] for x in h]; dates = [x[0] for x in h]
    p = prev.get(r["code"]); w = r["warn"]
    if p and p[0] == w and p[1]: since, known = p[1], bool(p[2])
    else: since, known = snap, (not first_run) or w == "00"
    fc = None
    if w in ("01", "02"): fc = {"up": WF.up_forecast(closes, snap, w, HOL)}
    if w in ("02", "03"):
        hf = WF.halt_forecast(closes, dates, w, since, known)
        fc = {**(fc or {}), "halt": hf}
    heat = WF.heat_ratios([(x[1], x[2], x[3], x[4]) for x in h]) if len(h) >= 43 else None
    if heat and not (r["so"] or heat["price"] >= 115): heat = None
    if len(closes) >= 2 and closes[-2]: r["chg"] = round((closes[-1] / closes[-2] - 1) * 100, 2)   # KIS 등락률은 장 시작 전 0 으로 나오므로 종가 이력으로 계산
    rows.append((r["code"], snap, r["name"], w, r["so"], r["vi"], r["stat"], r["halted"], r["caut"], r["price"], r["chg"], since, known, Json(fc) if fc else None, Json(heat) if heat else None))
if rows:
    execute_values(cur, """insert into market_warn(code,snap_date,name,warn_cls,short_over,vi,stat_cls,halted,caution_yn,price,chg_pct,since,since_known,forecast,heat)
      values %s on conflict(code,snap_date) do update set name=excluded.name,warn_cls=excluded.warn_cls,short_over=excluded.short_over,vi=excluded.vi,
      stat_cls=excluded.stat_cls,halted=excluded.halted,caution_yn=excluded.caution_yn,price=excluded.price,chg_pct=excluded.chg_pct,since=excluded.since,
      since_known=excluded.since_known,forecast=excluded.forecast,heat=excluded.heat,updated_at=now()""", rows)
    # 정상(00)·상태 없는 종목 행은 용량 절약을 위해 저장하지 않음 → 경보/과열근접/VI 있는 종목만 남김
    cur.execute("delete from market_warn where snap_date=%s and warn_cls='00' and not coalesce(short_over,false) and not coalesce(halted,false) and coalesce(stat_cls,'') not in ('51','58','59') and (vi is null or vi in ('','N','0')) and heat is null", (snap,))
rep = [f"# 시장경보 수집 결과 (KIS 현재가)\n- 기준일 {snap} · 조회 {len(out)}/{len(stocks)} · 실패 {len(fails)}\n- 첫 응답 필드 예시: `{json.dumps(raw0, ensure_ascii=False)}`"]
rep.append(f"- 실패 종목: {fails}")
cnt = {}
for r in out: cnt[r["warn"]] = cnt.get(r["warn"], 0) + 1
rep.append(f"- 단계별: {json.dumps(cnt, ensure_ascii=False)} · 단기과열 {sum(r['so'] for r in out)} · 거래정지 {sum(r['halted'] for r in out)} · VI 발동 {sum(1 for r in out if r['vi'] not in (None,'','N','0'))}")
cls = {"01": "투자주의", "02": "투자경고", "03": "투자위험"}
for r in flag: rep.append(f"  · {r['name']}({r['code']}) {cls.get(r['warn'],'')}{' 단기과열' if r['so'] else ''}{' 거래정지' if r['halted'] else ''} stat={r['stat']} {r['price']} ({r['chg']}%)")
open("market_warn.md", "w", encoding="utf-8").write("\n".join(rep)); print("\n".join(rep))
