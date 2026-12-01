# -*- coding: utf-8 -*-
"""복기(2026-12-01): 장 마감 뒤 '오늘 많이 오른 종목'과 '자동매매(A·C·D)가 산 종목'을 비교하고,
못 잡은 종목은 전략별로 어디서·왜 탈락했는지 판정해 review_daily 에 저장합니다. AI(Gemini)는 결과 요약을 보고 '보완 포인트 한 줄'만 씁니다.

자료: daily_price(DB 종목 등락률 상위 20) · auto_runs(선정·주문) · auto_diag(장중 회차별 탈락 사유 — 릴레이 서버가 기록)
      · auto_strategies(시총 등 대상 조건) · 릴레이 /live-all(증권사 상승률 순위 → DB 밖 종목 최대 10개)
사용: SUPABASE_DB_URL=... [GEMINI_API_KEY=...] python 286_review.py [--date YYYY-MM-DD] [--report r.md] [--no-ai]
여러 번 실행해도 안전(같은 날짜는 덮어씀). 표가 없으면 만듭니다.
"""
import os, sys, re, json, datetime, time
import psycopg2, psycopg2.extras, requests

DB_URL = os.environ.get("SUPABASE_DB_URL", "")
KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-flash-latest"
RELAY = os.environ.get("RELAY_HTTP_BASE", "https://kis-relay-server.onrender.com")
ARGS = sys.argv[1:]
def arg(n, d=None): return ARGS[ARGS.index(n) + 1] if n in ARGS and ARGS.index(n) + 1 < len(ARGS) else d
REPORT = arg("--report", "review_report.md")
TOPN, OUTN = 20, 10
LETTERS = ("A", "C", "D")
EXCL = re.compile(r"스팩|ETN|KODEX|TIGER|KBSTAR|ARIRANG|HANARO|KOSEF|SOL |ACE |RISE |PLUS |TIMEFOLIO|WON |BNK |마이티|히어로즈|인버스|레버리지|선물")
lines = []
def log(m=""): print(m, flush=True); lines.append(str(m))
def f(v):
    try:
        x = float(v); return x if x == x else None
    except (TypeError, ValueError): return None

DDL = """
create table if not exists auto_diag (
  trade_date date not null, strategy_id text not null, code text not null, name text,
  stage text, fails jsonb, v jsonb, best_at timestamptz, pass_at timestamptz, pass_px numeric, n integer,
  updated_at timestamptz not null default now(), primary key (trade_date, strategy_id, code));
create table if not exists review_daily (
  trade_date date primary key, created_at timestamptz not null default now(),
  payload jsonb not null, ai_comment text, ai_model text);
do $$ begin
  alter table public.auto_diag enable row level security;
  alter table public.review_daily enable row level security;
  drop policy if exists "public read" on public.auto_diag;  create policy "public read" on public.auto_diag for select using (true);
  drop policy if exists "public read" on public.review_daily; create policy "public read" on public.review_daily for select using (true);
  begin
    revoke insert, update, delete, truncate on public.auto_diag from anon, authenticated;
    revoke insert, update, delete, truncate on public.review_daily from anon, authenticated;
    grant select on public.auto_diag to anon, authenticated; grant select on public.review_daily to anon, authenticated;
  exception when undefined_object then null; end;
end $$;
"""

def norm_fail(s):
    """탈락 사유를 조건 이름으로 묶음(숫자 제거): '체결강도 95%' → '체결강도', '거래대금 30억 (하한 50억)' → '거래대금 하한'"""
    s = str(s)
    rules = [(r"^체결강도|체결강도 \d", "체결강도"), (r"외국인", "외국인 순매수"), (r"기관", "기관 순매수"), (r"프로그램", "프로그램 순매수"),
             (r"^거래대금 [\d–.]+배", "거래 증가 배수"), (r"분당 거래대금", "분당 거래대금"), (r"거래대금", "거래대금 하한"),
             (r"시가 대비", "시가 대비 상승폭"), (r"^갭", "갭 상한"), (r"이미 과열|등락률 .*% \(", "등락률 상한"),
             (r"초반 고가", "장 초반 고가 미돌파"), (r"최근 \d+분", "최근 상승 속도"), (r"보조", "보조 조건"), (r"점수 순위", "점수 순위 밖"),
             (r"추세|60일|120일", "이평선 추세"), (r"매집", "스마트머니 매집"), (r"시총", "시가총액"), (r"기준봉", "기준봉·눌림 조건"),
             (r"대상 밖", "평가 순번 밖"), (r"보유", "이미 보유"), (r"스크리너", "스크리너 자료 없음"), (r"손익비", "손익비 미달")]
    for pat, lab in rules:
        if re.search(pat, s): return lab
    return re.sub(r"[\d.,+\-–%억만원()]+", "", s).strip()[:20] or "기타"

def main():
    con = psycopg2.connect(DB_URL); con.autocommit = True
    cur = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute(DDL)
    D = arg("--date")
    if not D:
        cur.execute("select max(trade_date)::text d from daily_price"); D = cur.fetchone()["d"]
    log(f"# 복기 {D}")

    # ① DB 종목 등락률 상위 20 (ETF·스팩 등 제외)
    cur.execute("""select p.code, s.name, s.security_type, p.open, p.high, p.close, p.change_pct::float chg, p.trade_amount, p.market_cap
                   from daily_price p join stocks s on s.code=p.code
                   where p.trade_date=%s and p.change_pct is not null order by p.change_pct desc limit 80""", (D,))
    PREF = re.compile(r"우[A-C]?$|\d우[A-C]?\(|우선주")   # 우선주 제외(security_type 이 STOCK 으로 잘못 들어간 종목도 이름으로 거름)
    top = [r for r in cur.fetchall() if not EXCL.search(r["name"] or "") and r.get("security_type") != "PREF" and not PREF.search(r["name"] or "")][:TOPN]
    codes = [r["code"] for r in top]
    sec = {}
    if codes:
        cur.execute("select distinct on (code) code, sector from v_screener where code = any(%s) order by code, trade_date desc", (codes,))
        sec = {r["code"]: r["sector"] for r in cur.fetchall()}
    cur.execute("select count(*) n from stocks"); n_db = cur.fetchone()["n"]

    # ② 전략(A·C·D)과 오늘 실행 기록
    cur.execute("select id, name, params from auto_strategies")
    strat = {r["id"]: r for r in cur.fetchall()}
    cur.execute("select strategy_id, payload from auto_runs where trade_date=%s", (D,))
    runs = {}
    for r in cur.fetchall():
        p = r["payload"] or {}; L = p.get("letter") or (strat.get(r["strategy_id"], {}).get("params") or {}).get("letter")
        side = ((strat.get(r["strategy_id"], {}).get("params") or {}).get("execMode") or "paper")
        if L in LETTERS and r["strategy_id"] in strat and side == "paper":
            if L not in runs or len(p.get("picks") or []) > len(runs[L][1].get("picks") or []): runs[L] = (r["strategy_id"], p)
    log(f"- 대상 전략: " + ", ".join(f"{L}={runs[L][0]}" for L in sorted(runs)))
    cur.execute("select strategy_id, code, stage, fails, v, best_at, pass_at, pass_px from auto_diag where trade_date=%s and code = any(%s)", (D, codes))
    diag = {(r["strategy_id"], r["code"]): r for r in cur.fetchall()}
    cur.execute("select count(*) n from auto_diag where trade_date=%s", (D,)); n_diag = cur.fetchone()["n"]
    # 장중 진단 기록이 없는 종목(기록 시작 전 날짜 등)은 장 마감 자료로 1차 조건을 추정 판정 — 화면에 '종가 기준 추정'으로 표시
    scr0 = {}
    if codes:
        cur.execute("""select distinct on (code) code, close, ma60, ma120 from v_screener where code = any(%s) and trade_date < %s
                       order by code, trade_date desc""", (codes, D))
        scr0 = {r["code"]: r for r in cur.fetchall()}
    smx = {}
    for w in {str(((strat.get(runs[L][0]) or {}).get("params") or {}).get("smxWin") or "126") for L in runs}:
        cur.execute("select code, st from smx_state where win=%s and code = any(%s)", (w, codes)); smx[w] = {r["code"]: r["st"] for r in cur.fetchall()}

    # ③ 오늘 매수한 종목(A·C·D 가상) + 종가 기준 수익률
    bought = []
    allbuy = {}
    for L, (sid, p) in runs.items():
        names = {x["code"]: x.get("name") for x in p.get("picks") or []}
        for code, o in (p.get("orders") or {}).items():
            if not o or o.get("st") not in ("filled", "partial") and not (f(o.get("filled")) or 0) > 0: continue
            allbuy.setdefault(code, []).append(L)
            bought.append({"letter": L, "code": code, "name": names.get(code) or code, "avg": f(o.get("avg")) or f(o.get("buy")), "qty": o.get("filled") or o.get("qty")})
    if bought:
        cur.execute("select code, close, change_pct::float chg from daily_price where trade_date=%s and code = any(%s)", (D, [b["code"] for b in bought]))
        cl = {r["code"]: r for r in cur.fetchall()}
        for b in bought:
            c = cl.get(b["code"]) or {}
            b["close"] = f(c.get("close")); b["chg"] = f(c.get("chg"))
            b["ret"] = round((b["close"] / b["avg"] - 1) * 100, 2) if b.get("close") and b.get("avg") else None
            b["inTop"] = b["code"] in codes

    # ④ 상위 20 × 전략 판정
    def verdict(L, r):
        if L not in runs: return {"k": "off", "t": "오늘 실행 기록 없음"}
        sid, p = runs[L]; P = (strat.get(sid) or {}).get("params") or {}
        code = r["code"]; o = (p.get("orders") or {}).get(code)
        pk = next((x for x in p.get("picks") or [] if x.get("code") == code), None)
        if o and (o.get("st") in ("filled", "partial") or (f(o.get("filled")) or 0) > 0):
            return {"k": "buy", "t": f"매수 {int(f(o.get('avg')) or 0):,}원", "avg": f(o.get("avg"))}
        if pk:
            why = (o or {}).get("why") or ("주문 전 마감·미승인" if not o else o.get("st"))
            return {"k": "pick", "t": f"선정·미매수 — {why}", "fails": [str(why)]}
        mc = f(r.get("market_cap")); lo, hi = f(P.get("capMinEok")), f(P.get("capMaxEok"))
        if mc and lo and mc < lo * 1e8: return {"k": "univ", "t": f"시총 {mc/1e8:,.0f}억 (하한 {lo:,.0f}억)", "fails": ["시총 하한"]}
        if mc and hi and mc >= hi * 1e8: return {"k": "univ", "t": f"시총 {mc/1e8:,.0f}억 (상한 {hi:,.0f}억)", "fails": ["시총 상한"]}
        d = diag.get((sid, code))
        if d:
            fl = d.get("fails") or []
            if d.get("stage") == "pass": return {"k": "pick", "t": "조건 통과(선정 시 순위 밖·회차 차이)", "fails": ["점수 순위 밖"], "at": str(d.get("pass_at") or "")[11:16], "px": f(d.get("pass_px"))}
            return {"k": "fail", "t": " · ".join(fl[:3]) or d.get("stage"), "fails": fl, "n": len(fl), "stage": d.get("stage"),
                    "at": str(d.get("best_at") or "")[11:16], "v": d.get("v")}
        rj = next((x for x in p.get("rejected") or [] if x.get("code") == code), None)
        if rj: return {"k": "fail", "t": " · ".join(rj.get("fails") or [])[:120], "fails": rj.get("fails") or []}
        if L == "D": return {"k": "univ", "t": "관찰 대상 아님(최근 기준봉 없음)", "fails": ["기준봉·눌림 조건"]}
        if L in ("A", "C"): return estimate(L, P, r)
        return {"k": "none", "t": "장중 평가 기록 없음(진단 기록 전이거나 선정 회차·풀 밖)", "fails": []}


    def estimate(L, P, r):
        """진단 기록이 없을 때: 장 마감 값으로 그 전략의 1차 조건을 판정(장중 시점 값이 아니라 추정)"""
        fl = []; chg = f(r["chg"]) or 0; op, cl, amt = f(r["open"]), f(r["close"]), f(r["trade_amount"]) or 0
        prev = cl / (1 + chg / 100) if cl and chg > -99 else None
        orise = (cl / op - 1) * 100 if op and cl else None
        if L == "A":
            s0 = scr0.get(r["code"])
            if not s0: fl.append("스크리너 자료 없음")
            else:
                c0, m60, m120 = f(s0["close"]), f(s0["ma60"]), f(s0["ma120"])
                if P.get("maAbove120") and not (m120 and c0 and c0 > m120): fl.append("종가 120일선 아래")
                elif P.get("maTrend") and not (m60 and m120 and c0 and c0 > m60 > m120): fl.append("추세(종가>60일>120일선) 아님")
            st = smx.get(str(P.get("smxWin") or "126"), {}).get(r["code"])
            if P.get("smx", "cont_stall") != "off" and not (st == "CONT" or (P.get("smx") == "cont_stall" and st == "STALL")): fl.append("스마트머니 매집 아님")
            if f(P.get("amtMinEok")) and amt < f(P.get("amtMinEok")) * 1e8: fl.append(f"거래대금 {amt/1e8:,.0f}억 (하한 {f(P.get('amtMinEok')):,.0f}억)")
            if orise is not None and f(P.get("openRiseMax")) is not None and orise > f(P.get("openRiseMax")): fl.append(f"시가 대비 +{orise:.1f}% (한도 +{f(P.get('openRiseMax')):g}%)")
        elif L == "C":
            gap = (op / prev - 1) * 100 if op and prev else None
            if gap is not None and f(P.get("gapMaxPct")) is not None and gap > f(P.get("gapMaxPct")): fl.append(f"갭 {gap:.1f}% (상한 {f(P.get('gapMaxPct')):g}%)")
            if f(P.get("chgMaxPct")) and chg >= f(P.get("chgMaxPct")): fl.append(f"등락률 {chg:.1f}% ({f(P.get('chgMaxPct')):g}% 이상은 이미 과열)")
            if orise is not None and f(P.get("openRiseMax")) is not None and orise > f(P.get("openRiseMax")): fl.append(f"시가 대비 {orise:.1f}% (최대 +{f(P.get('openRiseMax')):g}%)")
            if f(P.get("amtMinEok")) and amt < f(P.get("amtMinEok")) * 1e8: fl.append(f"거래대금 {amt/1e8:,.0f}억 (하한 {f(P.get('amtMinEok')):,.0f}억)")
        if not fl: return {"k": "none", "t": "종가 기준 1차 조건은 충족 — 장중 세부 조건(수급·체결강도·속도)은 기록 없음", "fails": [], "est": True}
        return {"k": "fail", "t": " · ".join(fl[:3]) + " (종가 기준 추정)", "fails": fl, "n": len(fl), "est": True, "stage": "base"}

    rows = []
    for r in top:
        vs = {L: verdict(L, r) for L in LETTERS}
        rows.append({"code": r["code"], "name": r["name"], "chg": round(f(r["chg"]) or 0, 2), "close": f(r["close"]), "open": f(r["open"]), "high": f(r["high"]),
                     "amt": f(r["trade_amount"]), "mc": f(r["market_cap"]), "sector": sec.get(r["code"]), "s": vs,
                     "caught": any(v["k"] == "buy" for v in vs.values())})

    # ⑤ 탈락 원인 집계(못 잡은 종목 기준, 전략별)
    cnt = {}
    for row in rows:
        if row["caught"]: continue
        for L, v in row["s"].items():
            for x in set(norm_fail(s) for s in (v.get("fails") or [])):
                cnt.setdefault(L, {}); cnt[L][x] = cnt[L].get(x, 0) + 1
    fails = {L: sorted(([k, n] for k, n in c.items()), key=lambda t: -t[1])[:8] for L, c in cnt.items()}
    near = sorted([{"code": r["code"], "name": r["name"], "chg": r["chg"], "L": L, "fails": v.get("fails")} for r in rows if not r["caught"]
                   for L, v in r["s"].items() if v["k"] == "fail" and v.get("n") == 1], key=lambda x: -x["chg"])[:10]

    # ⑥ DB 밖 상승 종목(증권사 상승률 순위, 최대 10)
    outside, out_err = [], None
    try:
        j = requests.get(RELAY + "/live-all?sort=up", timeout=40).json()
        if j.get("ok"):
            cur.execute("select code from stocks where code = any(%s)", ([x["code"] for x in j.get("rows") or []],))
            have = {x["code"] for x in cur.fetchall()}
            outside = [{"code": x["code"], "name": x["name"], "kind": x.get("kind"), "chg": x.get("changePct"), "price": x.get("price"), "amt": x.get("amt")}
                       for x in j.get("rows") or [] if x.get("code") not in have][:OUTN]
            ts = j.get("ts")
            if ts and datetime.datetime.fromtimestamp(ts / 1000, datetime.timezone(datetime.timedelta(hours=9))).date().isoformat() != D:
                out_err = "순위 조회 시각이 복기 날짜와 달라 참고용"
        else: out_err = str(j.get("err") or j.get("error"))
    except Exception as ex:
        out_err = str(ex)[:120]

    avg = lambda xs: round(sum(xs) / len(xs), 2) if xs else None
    summ = {"topAvg": avg([r["chg"] for r in rows]), "buyAvg": avg([b["ret"] for b in bought if b.get("ret") is not None]), "nTop": len(rows),
            "caught": sum(1 for r in rows if r["caught"]), "picked": sum(1 for r in rows if any(v["k"] in ("buy", "pick") for v in r["s"].values())),
            "byL": {L: {"buy": sum(1 for r in rows if r["s"][L]["k"] == "buy"), "pick": sum(1 for r in rows if r["s"][L]["k"] == "pick"),
                        "fail": sum(1 for r in rows if r["s"][L]["k"] == "fail"), "univ": sum(1 for r in rows if r["s"][L]["k"] == "univ")} for L in LETTERS},
            "nBuy": len(bought), "nDb": n_db, "nDiag": n_diag}
    payload = {"date": D, "summary": summ, "top": rows, "bought": bought, "fails": fails, "near": near, "outside": outside, "outsideErr": out_err,
               "strategies": {L: {"sid": runs[L][0], "name": (strat.get(runs[L][0]) or {}).get("name")} for L in runs}}
    log(f"- 상위 {len(rows)} 평균 {summ['topAvg']}% · 매수 {len(bought)}종목 평균 {summ['buyAvg']}% · 포착 {summ['caught']}/{len(rows)} · 진단행 {n_diag}")
    for L in LETTERS: log(f"- {L} 탈락 원인: {fails.get(L)}")
    log(f"- DB 밖 {len(outside)}종목 {out_err or ''}")

    # ⑦ AI 한 줄 코멘트
    comment, used = None, None
    if KEY and "--no-ai" not in ARGS:
        brief = {"날짜": D, "상위20_평균등락": summ["topAvg"], "우리매수_평균수익": summ["buyAvg"], "상위20중_매수": summ["caught"], "전략별": summ["byL"],
                 "전략별_탈락원인": fails, "조건1개만_미달": [(x["name"], x["L"], x["fails"]) for x in near[:6]]}
        prompt = ("너는 한국 주식 자동매매 전략 점검 도우미다. 아래는 오늘 등락률 상위 20종목을 우리 전략 A(수급 돌파 장중)·C(장초 상승 포착)·D(눌림목)가 "
                  "왜 놓쳤는지 집계한 결과다. 조건을 어떻게 보완하면 좋을지 '오늘의 보완 포인트'를 한국어 한 문장(100자 이내)으로 써라. "
                  "하루 결과라 확정하지 말고 '지켜볼 점' 톤으로, 투자 권유 표현은 쓰지 마라. JSON {\"comment\":\"...\"}만 출력.\n\n"
                  + json.dumps(brief, ensure_ascii=False))
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3}}
        for m in [MODEL, MODEL, "gemini-flash-lite-latest"]:
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", params={"key": KEY}, json=body, timeout=120)
                if r.status_code == 200:
                    t = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    comment = str(json.loads(re.sub(r"^```(json)?|```$", "", t.strip())).get("comment") or "").strip()[:200] or None; used = m; break
                log(f"- Gemini {m} HTTP {r.status_code}"); time.sleep(15)
            except Exception as ex:
                log(f"- Gemini 오류 {str(ex)[:100]}"); time.sleep(10)
    log(f"- AI: {comment}")
    cur.execute("""insert into review_daily(trade_date, payload, ai_comment, ai_model, created_at) values (%s,%s,%s,%s,now())
                   on conflict (trade_date) do update set payload=excluded.payload, ai_comment=coalesce(excluded.ai_comment, review_daily.ai_comment),
                   ai_model=coalesce(excluded.ai_model, review_daily.ai_model), created_at=now()""",
                (D, json.dumps(payload, ensure_ascii=False, default=str), comment, used))
    log("- 저장 완료")

if __name__ == "__main__":
    try: main()
    finally:
        if REPORT: open(REPORT, "w", encoding="utf-8").write("\n".join(lines))
