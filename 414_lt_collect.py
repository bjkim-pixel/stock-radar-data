# -*- coding: utf-8 -*-
"""장기 투자 페이지용 데이터: 시총 상위 100종목(고정 목록) × 분기말 종가(KIS 월봉, 수정주가+원주가) + 배당(2021~).
테이블: lt_stock(고정 100종목) · lt_quarter(분기말·현재월 종가) · lt_div(배당, 수정주가 환산 계수 포함).
기존 daily_price·stock_dividends 는 건드리지 않습니다. 사용법: python 414_lt_collect.py [all|prices|div] [종목수 제한]
고정 목록: lt_stock 이 비어 있을 때만 v_screener 최신일 시총 상위 100으로 만들고, REFRESH_LIST=1 일 때만 다시 만듭니다."""
import os, sys, time, datetime as dt, importlib, requests, psycopg2
import kis_http   # 연결 재사용·초당 제한 공유(2026-12-23)
from psycopg2.extras import execute_values
MODE = sys.argv[1] if len(sys.argv) > 1 else "all"
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 0
KIS_KEY = os.environ["KIS_APP_KEY"]; KIS_SECRET = os.environ["KIS_APP_SECRET"]
tok = importlib.import_module("72_kis_token").get_token_cached()
BASE = "https://openapi.koreainvestment.com:9443"
TODAY = (dt.datetime.utcnow() + dt.timedelta(hours=9)).date(); START = "20210101"
con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); con.autocommit = True; cur = con.cursor()
L = ["# 장기 투자 데이터 수집", f"- 실행 {TODAY} · 모드 {MODE}"]
cur.execute("""
create table if not exists lt_stock(code text primary key, name text, sector text, rank int, cap_eok numeric, base_date date, updated_at timestamptz default now());
create table if not exists lt_quarter(code text not null, ym text not null, price_date date, close_adj numeric, close_raw numeric, updated_at timestamptz default now(), primary key(code, ym));
create table if not exists lt_div(code text not null, record_date date not null, divi_kind text not null, dps numeric, adj_factor numeric, ex_date date, updated_at timestamptz default now(), primary key(code, record_date, divi_kind));
do $$ declare t text; begin
  foreach t in array array['lt_stock','lt_quarter','lt_div'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists "public read" on public.%I', t);
    execute format('create policy "public read" on public.%I for select using (true)', t);
    begin
      execute format('revoke insert, update, delete, truncate, trigger, references on public.%I from anon, authenticated', t);
      execute format('grant select on public.%I to anon, authenticated', t);
    exception when undefined_object then null; end;
  end loop; end $$;
notify pgrst, 'reload schema';""")
# 1) 고정 100종목
cur.execute("select count(*) from lt_stock"); have = cur.fetchone()[0]
if have == 0 or os.environ.get("REFRESH_LIST") == "1":
    cur.execute("select max(trade_date) from daily_price where volume>0"); bd = cur.fetchone()[0]
    cur.execute("""select code,name,sector,market_cap/1e8 from v_screener where trade_date=%s and code ~ '^[0-9A-Z]{6}$' and code not in ('000880','009830') and market_cap is not null order by market_cap desc limit 100""", (bd,))
    rows = cur.fetchall()
    if os.environ.get("REFRESH_LIST") == "1": cur.execute("delete from lt_stock")
    execute_values(cur, "insert into lt_stock(code,name,sector,rank,cap_eok,base_date) values %s on conflict(code) do update set name=excluded.name,sector=excluded.sector,rank=excluded.rank,cap_eok=excluded.cap_eok,base_date=excluded.base_date,updated_at=now()",
                   [(r[0], r[1], r[2], i + 1, r[3], bd) for i, r in enumerate(rows)])
    L.append(f"- 목록 새로 만듦: 기준일 {bd} · {len(rows)}종목 · 1위 {rows[0][1]} · 100위 {rows[-1][1]}")
cur.execute("select code,name from lt_stock order by rank"); STK = cur.fetchall()
if LIMIT: STK = STK[:LIMIT]
L.append(f"- 대상 {len(STK)}종목")
def num(v):
    try: return float(str(v).replace(",", "").strip())
    except Exception: return None
def hdr(tr): return {"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {tok}", "appkey": KIS_KEY, "appsecret": KIS_SECRET, "tr_id": tr, "custtype": "P"}
def monthly(code, adj):
    """월봉 {YYYYMM: (일자, 종가)} — 2021-01 ~ 현재. adj=0 수정주가, 1 원주가"""
    out = {}
    for _ in range(4):
        time.sleep(0.13)
        try:
            j = requests.get(BASE + "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", timeout=30, headers=hdr("FHKST03010100"),
                params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": START, "FID_INPUT_DATE_2": TODAY.strftime("%Y%m%d"), "FID_PERIOD_DIV_CODE": "M", "FID_ORG_ADJ_PRC": str(adj)}).json()
        except Exception: time.sleep(1.5); continue
        if j.get("rt_cd") != "0":
            time.sleep(1.5)
            if _ == 3: raise RuntimeError(str(j.get("msg1")))
            continue
        for r in j.get("output2") or []:
            d = r.get("stck_bsop_date"); c = num(r.get("stck_clpr"))
            if d and c and c > 0: out[d[:6]] = (dt.datetime.strptime(d, "%Y%m%d").date(), c)
        return out
    raise RuntimeError("월봉 조회 실패")
CURYM = TODAY.strftime("%Y%m"); QM = {3, 6, 9, 12}
# 월봉 수정주가 보정이 이상한 종목은 분기말 일봉(마지막 거래일 종가)으로 직접 받는다 (DAILY_CODES 환경변수, 쉼표 구분)
DAILY = set(x for x in os.environ.get("DAILY_CODES", "").split(",") if x)
def qdaily(code, adj):
    out = {}
    for y in range(2021, TODAY.year + 1):
        for m in (3, 6, 9, 12):
            ym = f"{y}{m:02d}"
            if ym > CURYM: continue
            end = min(dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1), TODAY)
            for _ in range(4):
                time.sleep(0.13)
                try:
                    j = requests.get(BASE + "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", timeout=30, headers=hdr("FHKST03010100"),
                        params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": (end - dt.timedelta(days=12)).strftime("%Y%m%d"), "FID_INPUT_DATE_2": end.strftime("%Y%m%d"), "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": str(adj)}).json()
                except Exception: time.sleep(1.5); continue
                if j.get("rt_cd") != "0": time.sleep(1.5); continue
                rows = [(r["stck_bsop_date"], num(r.get("stck_clpr"))) for r in (j.get("output2") or []) if r.get("stck_bsop_date") and num(r.get("stck_clpr"))]
                if rows: d, c = max(rows); out[ym] = (dt.datetime.strptime(d, "%Y%m%d").date(), c)
                break
    # 현재월이 분기말이 아니면 최신 일봉 한 건 추가
    if CURYM not in out:
        j = requests.get(BASE + "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", timeout=30, headers=hdr("FHKST03010100"),
            params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": (TODAY - dt.timedelta(days=12)).strftime("%Y%m%d"), "FID_INPUT_DATE_2": TODAY.strftime("%Y%m%d"), "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": str(adj)}).json()
        rows = [(r["stck_bsop_date"], num(r.get("stck_clpr"))) for r in (j.get("output2") or []) if r.get("stck_bsop_date") and num(r.get("stck_clpr"))]
        if rows: d, c = max(rows); out[CURYM] = (dt.datetime.strptime(d, "%Y%m%d").date(), c)
    return out
bad = []; split = []; nq = 0; first = {}
if MODE in ("all", "prices"):
    for i, (code, name) in enumerate(STK, 1):
        try:
            a = qdaily(code, 0) if code in DAILY else monthly(code, 0); r = qdaily(code, 1) if code in DAILY else monthly(code, 1)
            rows = []
            for ym, (d, ca) in a.items():
                if int(ym[4:]) in QM or ym == CURYM:
                    rows.append((code, ym, d, ca, (r.get(ym) or (None, None))[1]))
            if rows:
                execute_values(cur, "insert into lt_quarter(code,ym,price_date,close_adj,close_raw) values %s on conflict(code,ym) do update set price_date=excluded.price_date,close_adj=excluded.close_adj,close_raw=excluded.close_raw,updated_at=now()", rows)
                nq += len(rows); first[code] = min(x[1] for x in rows)
            # 수정주가≠원주가인 달이 있으면 액면분할·무상증자 등 조정이 있었던 종목
            fac = [(ym, a[ym][1] / r[ym][1]) for ym in a if ym in r and abs(a[ym][1] / r[ym][1] - 1) > 0.005]
            if fac: split.append(f"{name}({code}) 최초 조정 {fac[0][0]}→계수 {fac[0][1]:.3f} · 최신 {fac[-1][0]} {fac[-1][1]:.3f}")
            if not rows: bad.append(f"{name}({code}) 월봉 없음")
        except Exception as e:
            bad.append(f"{name}({code}) 오류 {e}"); print("FAIL", code, e, flush=True)
        if i % 25 == 0: print(f"{i}/{len(STK)}", flush=True)
    L += [f"- 분기말·현재월 종가 {nq}행 저장", f"- 시작 분기가 2021-03이 아닌 종목(상장 이후만): " + ", ".join(f"{n}({first.get(c,'-')})" for c, n in STK if first.get(c, "202103") != "202103") ]
    L.append(f"- 수정주가≠원주가(분할 등 조정) {len(split)}종목:"); L += ["  - " + s for s in split]
# 2) 배당 (2021~오늘, 기준일 기준)
def d8(s):
    s = (s or "").replace("/", "").replace("-", "").strip()
    return dt.datetime.strptime(s, "%Y%m%d").date() if len(s) == 8 and s.isdigit() else None
def divs(code):
    for _ in range(3):
        time.sleep(0.12)
        try:
            j = requests.get(BASE + "/uapi/domestic-stock/v1/ksdinfo/dividend", timeout=20, headers=hdr("HHKDB669102C0"),
                params={"CTS": "", "GB1": "0", "F_DT": START, "T_DT": TODAY.strftime("%Y%m%d"), "SHT_CD": code, "HIGH_GB": ""}).json()
            if j.get("rt_cd") == "0": return j.get("output1") or []
            if "초당" in str(j.get("msg1", "")): time.sleep(1); continue
            raise RuntimeError(str(j.get("msg1")))
        except RuntimeError: raise
        except Exception: time.sleep(1)
    raise RuntimeError("배당 조회 실패")
_hol = set()
for _ln in open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".github", "holidays.txt"), encoding="utf-8"):
    _t = _ln.split("#")[0].strip()
    if len(_t) == 10: _hol.add(dt.date.fromisoformat(_t))
def _bd(d): return d.weekday() < 5 and d not in _hol and (d.month, d.day) not in ((12, 31), (1, 1))
def prev_bd(d, same=False):
    if not same: d -= dt.timedelta(days=1)
    while not _bd(d): d -= dt.timedelta(days=1)
    return d
def ex_date(rd): return prev_bd(prev_bd(rd, True))   # 2026-12-23: 기준일이 휴장일이면 그 전 영업일이 결제일(132 와 같은 규칙)
if MODE in ("all", "div"):
    nd = 0; big = []; nodiv = []
    for i, (code, name) in enumerate(STK, 1):
        try:
            # 수정 계수(수정주가 ÷ 원주가) — 기록 월의 값, 없으면 가장 가까운 이전 월
            cur.execute("select ym, close_adj/nullif(close_raw,0), close_adj from lt_quarter where code=%s and close_raw is not null order by ym", (code,))
            fx = cur.fetchall()
            def factor(d):
                ym = d.strftime("%Y%m"); f = None
                for y, v, _ in fx:
                    if y <= ym: f = float(v)
                    else:
                        if f is None: f = float(v)
                        break
                return f if f else 1.0
            rows = {}
            for r in divs(code):
                rd = d8(r.get("record_date")); dps = num(r.get("per_sto_divi_amt"))
                if not rd or not dps or dps <= 0 or r.get("sht_cd") != code or rd > TODAY: continue
                k = (code, rd, r.get("divi_kind") or ""); f = factor(rd)
                rows[k] = (code, rd, k[2], dps, f, ex_date(rd))
            if rows:
                execute_values(cur, "insert into lt_div(code,record_date,divi_kind,dps,adj_factor,ex_date) values %s on conflict(code,record_date,divi_kind) do update set dps=excluded.dps,adj_factor=excluded.adj_factor,ex_date=excluded.ex_date,updated_at=now()", list(rows.values()))
                nd += len(rows)
                for v in rows.values():
                    cur.execute("select close_raw from lt_quarter where code=%s and close_raw is not null and ym<=%s order by ym desc limit 1", (code, v[1].strftime("%Y%m")))
                    px = cur.fetchone()
                    if px and px[0] and v[3] / float(px[0]) > 0.15: big.append(f"{name} {v[1]} dps {v[3]:.0f} / 원주가 {float(px[0]):.0f}")
            else: nodiv.append(name)
        except Exception as e:
            bad.append(f"{name}({code}) 배당 오류 {e}"); print("FAIL div", code, e, flush=True)
        if i % 25 == 0: print(f"div {i}/{len(STK)}", flush=True)
    L += [f"- 배당 {nd}행 저장 · 배당 없음 {len(nodiv)}종목: " + ", ".join(nodiv), f"- 주당배당금이 주가의 15%를 넘는 행(점검) {len(big)}건:"] + ["  - " + b for b in big]
L += [f"- 오류 {len(bad)}건:"] + ["  - " + b for b in bad]
cur.execute("select count(*),count(distinct code),min(ym),max(ym) from lt_quarter"); L.append("- lt_quarter: " + str(cur.fetchone()))
cur.execute("select count(*),count(distinct code),min(record_date),max(record_date) from lt_div"); L.append("- lt_div: " + str(cur.fetchone()))
open("lt_report.md", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L))
