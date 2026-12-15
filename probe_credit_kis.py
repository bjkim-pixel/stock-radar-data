"""신용·예탁금 출처 시험(2026-12-15 bj 승인, 저장 없음).
금융투자협회 FreeSIS가 수집 서버에서 접속 시간 초과(11-25부터) → 한국투자증권 '국내 증시자금 종합'(FHKST649100C0) 으로 대신할 수 있는지 확인.
DB는 읽기 전용으로만 연결하고, KIS 토큰도 캐시만 읽음(새로 발급하지 않음). 결과는 credit_probe_report.md 하나.
"""
import os, json, time, datetime, requests, psycopg2

KIS = "https://openapi.koreainvestment.com:9443/uapi/domestic-stock/v1/quotations/mktfunds"
OUT = []
def log(s=""):
    print(s); OUT.append(s)

con = psycopg2.connect(os.environ["SUPABASE_DB_URL"])
con.set_session(readonly=True, autocommit=True)
cur = con.cursor()

log("# 신용·예탁금 출처 시험 (저장 없음)")
log(f"- 실행 시각(UTC): {datetime.datetime.utcnow():%Y-%m-%d %H:%M}")

# 1) FreeSIS 접속 다시 확인
try:
    t0 = time.time()
    r = requests.post("https://freesis.kofia.or.kr/meta/getMetaDataList.do", json={"dmSearch": {"tmpV40": "10", "tmpV41": "1", "tmpV1": "D",
                      "tmpV45": "20261201", "tmpV46": "20261212", "OBJ_NM": "STATSCU0100000070BO"}}, timeout=30,
                      headers={"Origin": "https://freesis.kofia.or.kr", "User-Agent": "Mozilla/5.0",
                               "Referer": "https://freesis.kofia.or.kr/stat/FreeSIS.do?parentDivId=MSIS10000000000000&serviceId=STATSCU0100000070"})
    log(f"- FreeSIS: HTTP {r.status_code}, {time.time()-t0:.1f}초, 행 {len((r.json() or {}).get('ds1') or []) if r.status_code == 200 else '-'}")
except Exception as ex:
    log(f"- FreeSIS: 실패 — {type(ex).__name__}: {str(ex)[:120]}")

# 2) KIS 토큰(캐시만)
cur.execute("select access_token, expires_at from kis_token where key_name='default'")
row = cur.fetchone()
if not row or not row[1] or row[1] <= datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5):
    log("- KIS 토큰 캐시가 없거나 만료 직전 — 새로 발급하지 않고 멈춤")
    open("credit_probe_report.md", "w").write("\n".join(OUT)); raise SystemExit(0)
hd = {"Content-Type": "application/json; charset=utf-8", "authorization": f"Bearer {row[0]}", "appkey": os.environ["KIS_APP_KEY"],
      "appsecret": os.environ["KIS_APP_SECRET"], "tr_id": "FHKST649100C0", "custtype": "P"}

kis = {}
for d in ("", "20261212", "20261125", "20261120"):
    time.sleep(1.0)
    try:
        r = requests.get(KIS, headers=hd, params={"FID_INPUT_DATE_1": d}, timeout=20)
        j = r.json()
    except Exception as ex:
        log(f"- KIS(입력일 {d or '빈값'}): 실패 — {str(ex)[:120]}"); continue
    rows = j.get("output") or []
    if isinstance(rows, dict): rows = [rows]
    log(f"- KIS(입력일 {d or '빈값'}): rt_cd={j.get('rt_cd')} msg={str(j.get('msg1'))[:60]} · 행 {len(rows)}"
        + (f" · 날짜 {rows[-1].get('bsop_date')}~{rows[0].get('bsop_date')}" if rows else ""))
    if rows and not kis:
        log(f"  · 필드: {', '.join(rows[0].keys())}")
        log(f"  · 첫 행: {json.dumps(rows[0], ensure_ascii=False)[:400]}")
    for x in rows:
        if x.get("bsop_date"): kis[x["bsop_date"]] = x

# 3) 11-25 전 저장값과 대조 (KIS 단위 억원, DB: CR:CREDIT_TOTAL 조원, CR:UNPAID 억원, season_money_daily 억원)
cur.execute("""select trade_date, symbol, close from global_series_daily where symbol in ('CR:CREDIT_TOTAL','CR:UNPAID')
               and trade_date between '2026-11-01' and '2026-11-25'""")
cr = {}
for d, s, v in cur.fetchall(): cr.setdefault(d.strftime("%Y%m%d"), {})[s] = float(v)
cur.execute("select d, deposit, credit from season_money_daily where d between '2026-11-01' and '2026-11-25'")
sm = {d.strftime("%Y%m%d"): (dp, c) for d, dp, c in cur.fetchall()}
log("")
log("| 날짜 | 신용 KIS(억) | 신용 저장(억) | 미수금 KIS | 미수금 저장 | 예탁금 KIS | 예탁금 저장 |")
log("|---|---|---|---|---|---|---|")
n = 0
for d in sorted(set(kis) & (set(cr) | set(sm)))[-12:]:
    x = kis[d]; c = cr.get(d, {}); s = sm.get(d, (None, None))
    f = lambda v: "-" if v in (None, "") else f"{float(v):,.0f}"
    log(f"| {d} | {f(x.get('crdt_loan_rmnd'))} | {f(c['CR:CREDIT_TOTAL']*1e4) if 'CR:CREDIT_TOTAL' in c else '-'} | {f(x.get('uncl_amt'))} | {f(c.get('CR:UNPAID'))} | {f(x.get('cust_dpmn_amt'))} | {f(s[0])} |")
    n += 1
log(f"\n- 겹치는 날 {n}일. KIS에서 받은 날 수 {len(kis)} ({min(kis) if kis else '-'}~{max(kis) if kis else '-'})")
open("credit_probe_report.md", "w").write("\n".join(OUT))
