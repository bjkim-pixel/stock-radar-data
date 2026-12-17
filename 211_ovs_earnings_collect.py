# -*- coding: utf-8 -*-
"""해외 종목(us_master, ETF 제외) 실적 → ovs_earnings 업서트. 자료: 네이버 증권 해외 재무(api.stock.naver.com/stock/{코드}/finance/{annual|quarter}).
네이버 해외 재무는 연간 최근 3년·분기 최근 5개, 항목 = 매출액·EBIT(영업이익)·당기순이익·EBITDA·세전손익·ROA·PER·PBR (EPS·예상치 없음).
DB에 쌓아 두므로 시간이 지나면 이력이 늘어남. 금액 단위 = 보고 통화 백만.
사용법: python 211_ovs_earnings_collect.py [--all] [종목코드,쉼표]
  기본  : 아직 실적이 없거나, 마지막 분기 다음 분기가 끝난 지 20일이 지난(새 실적이 나올 때가 된) 종목만
  --all : 전 종목 다시 받기(주 1회, 수정된 값 반영)
결과: ovs_earnings.md"""
import os, sys, re, time, datetime, requests, psycopg2
from psycopg2.extras import execute_values
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36", "Referer": "https://m.stock.naver.com/"}
ALL = "--all" in sys.argv
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
ONLY = [x for x in (ARGS[0] if ARGS else "").replace(" ", "").split(",") if x]
L = []
def log(m=""): print(m, flush=True); L.append(str(m))
# 네이버 행 제목 → 컬럼 (EPS·BPS·ROE 는 지금 네이버 해외에 없지만 생기면 받도록)
MAP = {"매출액": "sales", "EBIT": "op_profit", "영업이익": "op_profit", "당기순이익": "net_income", "EBITDA": "ebitda", "세전손익": "pretax",
       "ROA": "roa", "ROE": "roe", "PER": "per", "PBR": "pbr", "EPS": "eps", "BPS": "bps"}
SEC_F = ("sales", "op_profit", "net_income", "eps", "bps", "roe")   # 미국 종목은 SEC(212) 값이 있으면 네이버가 덮어쓰지 않음
F = ("sales", "op_profit", "net_income", "ebitda", "pretax", "roa", "roe", "per", "pbr", "eps", "bps")
SUF = {"NAS": [".O", "", ".K", ".N"], "NYS": ["", ".K", ".N", ".O"], "AMS": ["", ".K", ".A", ".N"]}   # 209_ovs_profile.py 와 같은 규칙
def cands(code, ex):
    if ex in SUF:
        b = [code]
        if "." in code: x = code.replace(".", ""); b += [x[:-1] + x[-1].lower(), code.replace(".", "-")]   # BRK.B → BRKb
        return [x + s for x in dict.fromkeys(b) for s in SUF[ex]]
    sfx = {"SHS": ".SS", "SZS": ".SZ", "TSE": ".T", "HKS": ".HK"}.get(ex)
    base = code.split(".")[0]
    return list(dict.fromkeys([code] + ([base + sfx] if sfx else [])))
def num(v):
    s = str(v if v is not None else "").replace(",", "").strip()
    if s in ("", "-", "N/A", "None"): return None
    try: return float(s)
    except Exception: return None
def get(nc, per):
    for k in range(4):
        time.sleep(0.5)
        try:
            r = requests.get(f"https://api.stock.naver.com/stock/{nc}/finance/{per}", headers=H, timeout=20)
            if r.status_code == 200:
                j = r.json()
                return j if isinstance(j, dict) and j.get("trTitleList") else None
            if r.status_code in (400, 404, 409): return None
            time.sleep(3 * (k + 1))   # 429 등 일시 제한
        except Exception: time.sleep(1.5)
    return None
def parse(j, freq):
    ccy = (re.match(r"\s*([A-Z]{3})", j.get("unit") or "") or [None, None])[1]
    out = {}
    for t in j.get("trTitleList") or []:
        key = t.get("key") or t.get("title") or ""
        m = re.fullmatch(r"(\d{4})\.(\d{2})\.(\d{2})", key)
        if not m: continue
        out[key] = {"period": m[1] + m[2], "end": f"{m[1]}-{m[2]}-{m[3]}", "est": t.get("isConsensus") == "Y", "ccy": ccy, **{f: None for f in F}}
    for row in j.get("rowList") or []:
        f = MAP.get((row.get("title") or "").strip())
        if not f: continue
        for key, v in (row.get("columns") or {}).items():
            if key in out and out[key][f] is None: out[key][f] = num(v.get("value") if isinstance(v, dict) else v)
    return [dict(r, freq=freq) for r in out.values()]

c = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c.autocommit = True; cur = c.cursor()
cur.execute("select code, kis_excd from us_master where not is_etf order by code")
ST = [r for r in cur.fetchall() if not ONLY or r[0] in ONLY]
cur.execute("select code, max(ncode), max(end_date) filter (where freq='Q') from ovs_earnings group by code")
KNOWN = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
today = datetime.date.today()
def due(code):
    if ALL or ONLY or code not in KNOWN or not KNOWN[code][1]: return True
    last = KNOWN[code][1]   # 마지막 분기 끝 → 다음 분기 끝(+3개월) + 20일이 지났으면 새 실적 확인
    y, m = last.year + (last.month + 2) // 12, (last.month + 2) % 12 + 1
    return datetime.date(y, m, 1) + datetime.timedelta(days=50) <= today
TODO = [r for r in ST if due(r[0])]
log(f"# 해외 종목 실적 수집 {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())} · {'전체' if ALL else '대상만'} · 등록 {len(ST)} · 이번 대상 {len(TODO)}")
ok = rows_n = 0; fail = []; t0 = time.time()
SQL = ("insert into ovs_earnings (code,freq,period,end_date,ccy," + ",".join(F) + ",is_est,src,ncode,updated_at) values %s "
       "on conflict (code,freq,period) do update set end_date=excluded.end_date, ccy=excluded.ccy, "
       + ", ".join((f"{f}=case when ovs_earnings.src like '%%sec%%' then coalesce(ovs_earnings.{f}, excluded.{f}) else coalesce(excluded.{f}, ovs_earnings.{f}) end"
                if f in SEC_F else f"{f}=coalesce(excluded.{f}, ovs_earnings.{f})") for f in F) +
       ", is_est=excluded.is_est, ncode=excluded.ncode, updated_at=now(), "
       "src=case when ovs_earnings.src is null or ovs_earnings.src='naver' then 'naver' when ovs_earnings.src like '%%naver%%' then ovs_earnings.src else ovs_earnings.src||'+naver' end")
for code, ex in TODO:
    tries = ([KNOWN[code][0]] if code in KNOWN and KNOWN[code][0] else []) + cands(code, ex)
    nc = a = None
    for x in dict.fromkeys(tries):
        a = get(x, "annual")
        if a: nc = x; break
    if not nc: fail.append(code); continue
    q = get(nc, "quarter")
    rs = parse(a, "A") + (parse(q, "Q") if q else [])
    rs = [r for r in rs if any(r[f] is not None for f in F)]
    uq = {}   # 같은 달에 끝나는 기간이 둘이면(회계연도 변경 등) 나중 것만
    for r in rs:
        k = (r["freq"], r["period"])
        if k not in uq or r["end"] > uq[k]["end"]: uq[k] = r
    rs = list(uq.values())
    if not rs: fail.append(code); continue
    vals = [(code, r["freq"], r["period"], r["end"], r["ccy"], *[r[f] for f in F], r["est"], "naver", nc, datetime.datetime.utcnow()) for r in rs]
    try: execute_values(cur, SQL, vals)
    except Exception as e: fail.append(f"{code}(저장 오류 {type(e).__name__})"); continue
    ok += 1; rows_n += len(vals)
log(f"저장 {ok}종목 · {rows_n}행 · 실패 {len(fail)} · {int(time.time() - t0)}초")
if fail: log("실패(네이버에 해외 재무 없음 등): " + ", ".join(fail))
cur.execute("select count(*), count(distinct code), pg_size_pretty(pg_total_relation_size('ovs_earnings')) from ovs_earnings")
n, nc_, sz = cur.fetchone(); log(f"표 전체 {n}행 · {nc_}종목 · {sz}")
open("ovs_earnings.md", "w", encoding="utf-8").write("\n".join(L))
