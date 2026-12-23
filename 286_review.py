# -*- coding: utf-8 -*-
"""복기(2026-12-01): 장 마감 뒤 '오늘 많이 오른 종목'과 '자동매매(A·C·D)가 산 종목'을 비교하고,
못 잡은 종목은 전략별로 어디서·왜 탈락했는지 판정해 review_daily 에 저장합니다. AI(Gemini)는 결과 요약을 보고 '보완 포인트 한 줄'만 씁니다.

자료: daily_price(DB 종목 등락률 +10% 이상 전 종목) · auto_runs(선정·주문) · auto_diag(장중 회차별 탈락 사유 — 릴레이 서버가 기록)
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
TOPN, OUTN = 200, 10
MIN_CHG = 10.0   # 2026-12-03: 상위 20이 아니라 '당일 +10% 이상 전 종목'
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

def hm(t):
    """DB 시각(UTC) → 한국 시각 HH:MM"""
    return t.astimezone(datetime.timezone(datetime.timedelta(hours=9))).strftime("%H:%M") if isinstance(t, datetime.datetime) else None

def norm_fail(s):
    """탈락 사유를 조건 이름으로 묶음(숫자 제거): '체결강도 95%' → '체결강도', '거래대금 30억 (하한 50억)' → '거래대금 하한'"""
    s = str(s)
    rules = [(r"시간별 종가|시 종가 [\d,]+원 ≤ 시가", "시간별 종가 ≤ 시가"), (r"^체결강도|체결강도 \d", "체결강도"), (r"외국인", "외국인 순매수"), (r"기관", "기관 순매수"), (r"프로그램", "프로그램 순매수"),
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
                   where p.trade_date=%s and p.change_pct is not null order by p.change_pct desc limit 400""", (D,))
    PREF = re.compile(r"우[A-C]?$|\d우[A-C]?\(|우선주")   # 우선주 제외(security_type 이 STOCK 으로 잘못 들어간 종목도 이름으로 거름)
    top = [r for r in cur.fetchall() if not EXCL.search(r["name"] or "") and r.get("security_type") != "PREF" and not PREF.search(r["name"] or "") and (r["chg"] or 0) >= MIN_CHG][:TOPN]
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
    RUNS = cur.fetchall()
    # 2026-12-23: 기본 전략(당일 주도주·상황판·신기록 등)은 설정을 고친 적이 없으면 auto_strategies 에 줄이 없다 → 실행 기록의 이름·조건으로 채움(빠져서 복기에 안 나오던 문제)
    cur.execute("select distinct on (strategy_id) strategy_id, strategy_name from auto_journal where strategy_name is not null order by strategy_id, trade_date desc")
    jname = {r["strategy_id"]: r["strategy_name"] for r in cur.fetchall()}
    for r in RUNS:
        p = r["payload"] or {}
        if r["strategy_id"] not in strat:
            strat[r["strategy_id"]] = {"id": r["strategy_id"], "name": (p.get("strategy") or {}).get("name") or jname.get(r["strategy_id"]) or r["strategy_id"],
                                       "params": {**(p.get("params") or {}), "execMode": "paper" if (p.get("engine") or "paper") == "paper" else p.get("engine")}}
    for sid, nm in jname.items(): strat.setdefault(sid, {"id": sid, "name": nm, "params": {"execMode": "paper"}})
    runs = {}
    runs_all = []   # 2026-12-04: 오늘 산 종목 표는 A·C·D 만이 아니라 가상으로 매수한 모든 전략(E·F 포함)을 대상으로
    for r in RUNS:
        p = r["payload"] or {}; L = p.get("letter") or (strat.get(r["strategy_id"], {}).get("params") or {}).get("letter")
        side = ((strat.get(r["strategy_id"], {}).get("params") or {}).get("execMode") or "paper")
        if r["strategy_id"] in strat and side == "paper": runs_all.append((L or "·", r["strategy_id"], p))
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

    # D 눌림목 판정용: 최근 일봉 + 스마트머니(1·3개월) 행
    H, smrows = {}, {}
    if codes:
        cur.execute("""select code, trade_date::text d, open::float o, high::float h, low::float l, close::float c, volume::float v, trade_amount::float a, weight_per_share::float w
                       from daily_price where code = any(%s) and trade_date >= (%s::date - 130) and trade_date < %s::date order by code, trade_date""", (codes, D, D))
        for x in cur.fetchall():
            if (x["v"] or 0) > 0 and datetime.date.fromisoformat(x["d"]).weekday() < 5: H.setdefault(x["code"], []).append(x)
        cur.execute("select code, win, st, lead_nm, lead_trend from smx_state where win in ('21','63') and code = any(%s)", (codes,))
        for x in cur.fetchall(): smrows.setdefault(x["code"], []).append(x)

    # ③ 오늘 매수한 종목(A·C·D 가상) + 종가 기준 수익률
    bought = []
    allbuy = {}
    for L, sid, p in runs_all:
        names = {x["code"]: x.get("name") for x in p.get("picks") or []}
        pkm = {x["code"]: x for x in p.get("picks") or []}
        for code, o in (p.get("orders") or {}).items():
            if not o or o.get("st") not in ("filled", "partial") and not (f(o.get("filled")) or 0) > 0: continue
            allbuy.setdefault(code, []).append(L)
            pk = pkm.get(code) or {}; ck = (o.get("snap") or {}).get("checks") or {}
            at = o.get("at")
            kst = datetime.datetime.utcfromtimestamp(at / 1000 + 9 * 3600).strftime("%H:%M") if isinstance(at, (int, float)) and at > 0 else None
            sc = pk.get("score") or {}
            bought.append({"letter": L, "sid": sid, "sname": (strat.get(sid) or {}).get("name"), "code": code, "name": names.get(code) or code,
                           "avg": f(o.get("avg")) or f(o.get("buy")), "qty": o.get("filled") or o.get("qty"), "at": kst,
                           "reasons": [str(x) for x in (pk.get("reasons") or [])][:8], "score": sc.get("total") if isinstance(sc, dict) else None,
                           "chk": {k: v for k, v in ck.items() if isinstance(v, dict)}})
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
            if d.get("stage") == "pass": return {"k": "pick", "t": "조건 통과(선정 시 순위 밖·회차 차이)", "fails": ["점수 순위 밖"], "at": hm(d.get("pass_at")), "px": f(d.get("pass_px"))}
            return {"k": "fail", "t": " · ".join(fl[:3]) or d.get("stage"), "fails": fl, "n": len(fl), "stage": d.get("stage"),
                    "at": hm(d.get("best_at")), "v": d.get("v")}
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


    DEFID = {"A": "intraday-default", "C": "ignite-default", "D": "pullback-default"}
    def PRM(L):
        sid = runs[L][0] if L in runs else DEFID[L]
        return (strat.get(sid) or {}).get("params") or {}
    def ck(lab, rule, val, ok, why="", src=None):
        return {"lab": lab, "rule": rule, "val": val, "ok": ok, "why": why, **({"src": src} if src else {})}
    def eokj(v):
        return "–" if v is None else (f"{v/1e12:,.1f}조" if abs(v) >= 1e12 else f"{v/1e8:,.0f}억")
    def signed(v):
        return "–" if v is None else (f"{v/1e8:+,.1f}억" if abs(v) >= 1e8 else f"{v/1e4:+,.0f}만")
    SMKO = {"CONT": "매집 지속", "STALL": "고점 후 정체", "LEAVE": "이탈 진행", "HEAVY": "이탈 심화", "OUT": "순유출", "NONE": "매집 이력 없음"}

    def common(r):
        chg = f(r["chg"]) or 0; op, cl, hi = f(r["open"]), f(r["close"]), f(r["high"]); amt = f(r["trade_amount"]) or 0
        prev = cl / (1 + chg / 100) if cl and chg > -99 else None
        return dict(chg=chg, op=op, cl=cl, hi=hi, amt=amt, mc=f(r["market_cap"]), prev=prev,
                    orise=(cl / op - 1) * 100 if op and cl else None, gap=(op / prev - 1) * 100 if op and prev else None)

    def chk_A(P, r, d):
        c = common(r); v = (d or {}).get("v") or {}; out = []
        lo = f(P.get("capMinEok"))
        if lo: out.append(ck("시가총액", f"{eokj(lo*1e8)} 이상", eokj(c["mc"]), c["mc"] is not None and c["mc"] >= lo * 1e8, f"시총 {eokj(c['mc'])} < 하한 {eokj(lo*1e8)}"))
        out.append(ck("상승 중", "등락률 0% 초과", f"{c['chg']:+.2f}%", c["chg"] > 0, "상승 종목 아님"))
        am = f(v.get("amt")); src = "장중" if am is not None else "종가"; am = am if am is not None else c["amt"]
        if f(P.get("amtMinEok")): out.append(ck("거래대금", f"{f(P['amtMinEok']):,.0f}억 이상", eokj(am), am >= f(P["amtMinEok"]) * 1e8, f"거래대금 {eokj(am)} < {f(P['amtMinEok']):,.0f}억", src))
        orr = f(v.get("openRise")); src = "장중" if orr is not None else "종가"; orr = orr if orr is not None else c["orise"]
        if orr is not None and f(P.get("openRiseMax")) is not None: out.append(ck("시가 대비 상승", f"+{f(P['openRiseMax']):g}% 이하", f"{orr:+.1f}%", orr <= f(P["openRiseMax"]), f"시가 대비 {orr:+.1f}% > 한도 +{f(P['openRiseMax']):g}% (이미 많이 오름)", src))
        s0 = scr0.get(r["code"])
        if P.get("maTrend") or P.get("maAbove120"):
            if not s0: out.append(ck("이평선 추세", "스크리너 자료", "자료 없음", False, "스크리너 자료 없음"))
            else:
                c0, m60, m120 = f(s0["close"]), f(s0["ma60"]), f(s0["ma120"]); val = f"종가 {c0:,.0f} · 60일 {m60:,.0f} · 120일 {m120:,.0f}" if c0 and m60 and m120 else "자료 부족"
                if P.get("maAbove120"): out.append(ck("이평선 추세", "종가 > 120일선", val, bool(m120 and c0 and c0 > m120), "종가가 120일선 아래"))
                else: out.append(ck("이평선 추세", "종가 > 60일선 > 120일선", val, bool(m60 and m120 and c0 and c0 > m60 > m120), "종가>60일>120일선 배열이 아님(정배열 아님)"))
        if P.get("smx", "off") != "off":
            st = smx.get(str(P.get("smxWin") or "126"), {}).get(r["code"]); ok = st == "CONT" or (P.get("smx") == "cont_stall" and st == "STALL")
            out.append(ck("스마트머니 매집", "지속" if P.get("smx") == "cont" else "지속 또는 고점 후 정체", SMKO.get(st, "자료 없음"), ok, f"매집 상태가 '{SMKO.get(st, '자료 없음')}'"))
        base_stop = d and d.get("stage") == "base"
        def intr(lab, rule, key, test, fmt, whyf):
            x = f(v.get(key))
            if x is not None: out.append(ck(lab, rule, fmt(x), test(x), whyf(x), "장중"))
            else: out.append(ck(lab, rule, "–", None, "1차 조건에서 탈락해 수급을 조회하지 않음" if base_stop else "장중 진단 기록 없음"))
        if not P.get("noCttr"): intr("체결강도", f"{f(P.get('cttrMin')):g}% 이상", "cttr", lambda x: x >= f(P["cttrMin"]), lambda x: f"{x:.0f}%", lambda x: f"체결강도 {x:.0f}% < {f(P['cttrMin']):g}%")
        for key, lab, mk in (("flowForeign", "외국인 순매수", "fAmt"), ("flowInst", "기관 순매수", "oAmt"), ("flowProgram", "프로그램 순매수", "pAmt")):
            if P.get(key) == "req": intr(lab, "0원 초과(필수)", mk, lambda x: x > 0, signed, lambda x, lab=lab: f"{lab[:-3]} {signed(x)} — 순매도")
        if d and d.get("stage") in ("rank", "pass", "eval") and any("점수 순위" in str(z) for z in (d.get("fails") or [])):
            out.append(ck("점수 순위", f"상위 {P.get('poolTop', 5)}개·업종당 {P.get('sectorMax', 2)}개", next(str(z) for z in d["fails"] if "점수 순위" in str(z)), False, "조건은 통과했지만 점수 순위에서 밀림"))
        return out

    def chk_C(P, r, d):
        c = common(r); v = (d or {}).get("v") or {}; fl = [str(z) for z in ((d or {}).get("fails") or [])]; out = []
        lo, hi = f(P.get("capMinEok")), f(P.get("capMaxEok"))
        if lo or hi:
            ok = c["mc"] is not None and (not lo or c["mc"] >= lo * 1e8) and (not hi or c["mc"] < hi * 1e8)
            out.append(ck("시가총액", f"{eokj((lo or 0)*1e8)} ~ {eokj((hi or 0)*1e8)}", eokj(c["mc"]), ok, f"시총 {eokj(c['mc'])} " + ("< 하한" if lo and c["mc"] is not None and c["mc"] < lo * 1e8 else "≥ 상한") ))
        gp = f(v.get("gap")); src = "장중" if gp is not None else "종가"; gp = gp if gp is not None else c["gap"]
        if gp is not None and f(P.get("gapMaxPct")) is not None: out.append(ck("시초 갭", f"{f(P['gapMaxPct']):g}% 이하", f"{gp:+.1f}%", gp <= f(P["gapMaxPct"]), f"갭 {gp:+.1f}% > 상한 {f(P['gapMaxPct']):g}% (처음부터 너무 오름)", src))
        ch = f(v.get("chg")); src = "장중" if ch is not None else "종가"; ch = ch if ch is not None else c["chg"]
        if f(P.get("chgMaxPct")): out.append(ck("등락률", f"0% 초과 ~ {f(P['chgMaxPct']):g}% 미만", f"{ch:+.2f}%", 0 < ch < f(P["chgMaxPct"]), f"등락률 {ch:+.1f}% — " + ("상승 아님" if ch <= 0 else f"{f(P['chgMaxPct']):g}% 이상은 이미 과열"), src))
        orr = f(v.get("openRise")); src = "장중" if orr is not None else "종가"; orr = orr if orr is not None else c["orise"]
        if orr is not None: out.append(ck("시가 대비 상승", f"+{f(P.get('openRiseMin') or 0):g}% ~ +{f(P.get('openRiseMax') or 99):g}%", f"{orr:+.1f}%",
                                          f(P.get("openRiseMin") or 0) <= orr <= f(P.get("openRiseMax") or 99), f"시가 대비 {orr:+.1f}% — " + ("너무 적게 오름" if orr < f(P.get("openRiseMin") or 0) else "너무 많이 오름"), src))
        am = f(v.get("amt")); src = "장중" if am is not None else "종가"; am = am if am is not None else c["amt"]
        am_am = max(f(P.get("amtMinEok")) or 0, 50); am_pm = f(P.get("amtMinEokPm")) or 100   # 저장값이 옛 값(30)이어도 서버는 시작 때 50·100 으로 올려 씀
        fl_am = am_pm if src == "종가" else am_am   # 종가 기준 누적 거래대금은 12시 이후 기준과 비교
        out.append(ck("거래대금", f"오전 {am_am:,.0f}억 · 12시 이후 {am_pm:,.0f}억", eokj(am), am >= fl_am * 1e8, f"거래대금 {eokj(am)} < {fl_am:,.0f}억", src))
        base_stop = d and d.get("stage") == "base"
        def intr(lab, rule, key, test, fmt, whyf, pat=None):
            x = f(v.get(key))
            if x is not None: out.append(ck(lab, rule, fmt(x), test(x), whyf(x), "장중")); return
            hit = next((z for z in fl if pat and re.search(pat, z)), None) if d else None
            if hit: out.append(ck(lab, rule, "–", False, hit, "장중")); return
            out.append(ck(lab, rule, "–", None, "앞 조건에서 탈락해 평가하지 않음" if base_stop else "장중 진단 기록 없음"))
        intr("최근 상승 속도", f"{f(P.get('riseWinMin') or 10):g}분 +{f(P.get('riseMinPct') or 0):g}% 이상", "riseWin", lambda x: x >= f(P["riseMinPct"]), lambda x: f"{x:+.1f}%", lambda x: f"최근 {P.get('riseWinMin', 10)}분 {x:+.1f}% < +{f(P['riseMinPct']):g}%", r"최근 \d+분")
        intr("분당 거래대금", f"{f(P.get('minMinAmtKrw') or 0)/1e4:,.0f}만 이상", "minAmt", lambda x: x >= f(P["minMinAmtKrw"]), lambda x: f"{x/1e4:,.0f}만", lambda x: f"분당 {x/1e4:,.0f}만 < {f(P['minMinAmtKrw'])/1e4:,.0f}만", r"분당 거래대금")
        intr("거래 증가 배수", f"직전 대비 {f(P.get('amtSurge') or 0):g}배 이상", "amtRatio", lambda x: x >= f(P["amtSurge"]), lambda x: f"{x:.1f}배", lambda x: f"{x:.1f}배 < {f(P['amtSurge']):g}배", r"거래대금 [\d–.]+배")
        hit = next((z for z in fl if re.search(r"초반 고가|고가보다", z)), None) if d else None
        out.append(ck("장 초반 고가 돌파", "장 초반(~09:10) 고가 위", "미돌파" if hit else ("돌파" if d and d.get("stage") in ("rank", "pass") else "–"), False if hit else (True if d and d.get("stage") in ("rank", "pass") else None), hit or ("" if d and d.get("stage") in ("rank", "pass") else "장중 진단 기록 없음"), "장중"))
        if d and d.get("stage") in ("eval", "rank", "pass") and (v.get("opt") is not None or v.get("cttr") is not None):
            met = [z for z in str(v.get("opt") or "").split("·") if z]; need = int(P.get("optMin") or 0)
            out.append(ck(f"보조 조건 {need}/5", "VWAP 위·고가 근처·체결강도·프로그램 순매수·호가(매도잔량≥매수잔량×2)", f"충족 {len(met)}개: {' · '.join(met) or '없음'}", len(met) >= need, f"보조 {len(met)}/{need}개 충족 — 부족: " + (" · ".join(z for z in ["VWAP 위", "고가 근처", "체결강도", "프로그램 순매수", "호가 매도/매수"] if not any(z[:3] in m for m in met)) or "–"), "장중"))
        else: out.append(ck(f"보조 조건 {int(P.get('optMin') or 0)}/5", "VWAP 위·고가 근처·체결강도 120%·프로그램 순매수·호가 매도≥매수×2", "–", None, "앞 조건에서 탈락해 평가하지 않음" if base_stop else "장중 진단 기록 없음"))
        return out

    def chk_D(P, r):
        c = common(r); code = r["code"]; hist = H.get(code, []); out = []
        lo = f(P.get("capMinEok"))
        if lo: out.append(ck("시가총액", f"{eokj(lo*1e8)} 이상", eokj(c["mc"]), c["mc"] is not None and c["mc"] >= lo * 1e8, f"시총 {eokj(c['mc'])} < 하한 {eokj(lo*1e8)}"))
        W, BD, CP, BA, BX = (f(P.get(k)) for k in ("pbWMin", "pbBodyPct", "pbClosePos", "pbBarAmtEok", "pbBarAmtX")); AGE = int(P.get("pbMaxAge") or 63); m = len(hist)
        cands = []
        for i, x in enumerate(hist):
            if m - i < 2 or m - i > AGE or not (x["o"] > 0 and x["h"] > x["l"]): continue
            body = (x["c"] - x["o"]) / x["o"] * 100; pos = (x["c"] - x["l"]) / (x["h"] - x["l"]) * 100
            pv = hist[max(0, i - 20):i]; avg = sum((y["a"] or 0) for y in pv) / len(pv) if len(pv) >= 10 else None
            mult = x["a"] / avg if avg else None; w = x["w"] or 0
            ps = [x["c"] > x["o"] and body >= BD, pos >= CP, x["a"] >= BA * 1e8, mult is not None and mult >= BX, w >= W]
            cands.append(dict(i=i, d=x["d"], body=body, pos=pos, a=x["a"], mult=mult, w=w, ps=ps, n=sum(ps), x=x))
        full = [z for z in cands if z["n"] == 5]
        if not cands:
            out.append(ck("기준봉(최근 %d거래일)" % AGE, "양봉·종가 상단·큰 거래대금·큰 무게", "일봉 없음", False, "최근 일봉 자료가 없음")); return out
        best = max(cands, key=lambda z: (z["n"], z["w"]))
        tag = best["d"][5:]; head = "기준봉 후보 " + tag
        out.append(ck("기준봉 양봉 몸통", f"시가 대비 +{BD:g}% 이상", f"{head}: {best['body']:+.1f}%", best["ps"][0], f"몸통 {best['body']:+.1f}% < +{BD:g}%"))
        out.append(ck("기준봉 종가 위치", f"고저 폭 상단 {CP:g}% 이상", f"{best['pos']:.0f}%", best["ps"][1], f"종가 위치 {best['pos']:.0f}% < {CP:g}%"))
        out.append(ck("기준봉 거래대금", f"{BA:,.0f}억 이상", eokj(best["a"]), best["ps"][2], f"{eokj(best['a'])} < {BA:,.0f}억"))
        out.append(ck("20일 평균 대비 배수", f"{BX:g}배 이상", "–" if best["mult"] is None else f"{best['mult']:.1f}배", best["ps"][3], "20일 평균 자료 부족" if best["mult"] is None else f"{best['mult']:.1f}배 < {BX:g}배"))
        out.append(ck("기준봉 무게/주식수", f"{W:g} 이상", f"{best['w']:.2f}", best["ps"][4], f"무게 {best['w']:.2f} < {W:g}"))
        if not full:
            out.append(ck("관찰 대상(무게 1·2위 기준봉)", f"최근 {AGE}거래일 내 기준봉", "기준봉 없음", False, "다섯 조건을 모두 만족하는 기준봉이 최근 %d거래일에 없음" % AGE))
            return out
        lv = sorted(full, key=lambda z: -z["w"])[:2]; mode = P.get("pbRef") or "close"; dip, brk, chase = f(P.get("pbDipPct") or 0), f(P.get("pbBreakPct") or 1), f(P.get("pbChasePct") or 6)
        chosen = None
        for rk, z in enumerate(lv, 1):
            x = z["x"]; ref = x["c"] if mode == "close" else (x["a"] / x["v"] if mode == "vwap" and x["v"] else x["o"]); sub = hist[z["i"]:]
            armed, dd, cross, minc = False, None, None, None
            for j in range(1, len(sub)):
                cc = sub[j]["c"]; minc = cc if minc is None or cc < minc else minc
                if cc < ref * (1 - dip / 100):
                    if not armed: dd = sub[j]["d"]
                    armed = True
                elif armed and cc >= ref * (1 + brk / 100): armed, dd, cross = False, None, sub[j]["d"]
            gap = (c["cl"] / ref - 1) * 100 if c["cl"] else None
            cur_ = dict(rk=rk, z=z, ref=ref, armed=armed, dd=dd, cross=cross, minc=minc, gap=gap)
            if chosen is None or (armed and not chosen["armed"]): chosen = cur_
            if armed: break
        z, ref = chosen["z"], chosen["ref"]
        out.append(ck("관찰 대상(무게 1·2위 기준봉)", f"최근 {AGE}거래일 내 기준봉", f"{z['d'][5:]} 기준봉 무게 {chosen['rk']}위 · 기준가 {ref:,.0f}", True))
        if chosen["armed"]: out.append(ck("기준가 아래로 눌림", f"종가가 기준가 {ref:,.0f} 아래로 내려간 뒤 되찾지 못함", f"{chosen['dd'][5:]} 종가가 기준가 아래로 빠짐", True))
        elif chosen["cross"]: out.append(ck("기준가 아래로 눌림", "기준가 아래로 눌린 상태", f"{chosen['cross'][5:]}에 이미 기준가를 되찾음", False, "눌림 뒤 기준가를 이미 회복해 눌림 상태가 아님"))
        else: out.append(ck("기준가 아래로 눌림", "종가가 기준가 아래로 내려간 적 있음", "기준가 아래 종가 없음" + (f" (최저 종가 {(chosen['minc']/ref-1)*100:+.1f}%)" if chosen["minc"] else ""), False, "기준봉 이후 종가가 기준가 밑으로 내려간 적이 없어 눌림 매수 대상 아님"))
        g = chosen["gap"]
        out.append(ck("오늘 기준가 돌파", f"기준가 +{brk:g}% ~ +{chase:g}%", "–" if g is None else f"{g:+.1f}%", g is not None and brk <= g <= chase,
                      "종가 자료 없음" if g is None else (f"기준가 대비 {g:+.1f}% — 아직 돌파 전" if g < brk else f"기준가 대비 {g:+.1f}% > +{chase:g}% (이미 많이 오름)")))
        if P.get("pbSmGate", True):
            by = {str(x["win"]): x for x in smrows.get(code, [])}; fl = []; vs = []
            for win, nm in (("21", "1개월"), ("63", "3개월")):
                x = by.get(win)
                if not x: fl.append(f"{nm} 자료 없음"); vs.append(f"{nm} –"); continue
                vs.append(f"{nm} {SMKO.get(x['st'], x['st'])}")
                if x["st"] not in ("CONT", "STALL"): fl.append(f"{nm}: {SMKO.get(x['st'], x['st'])}")
                elif x["lead_trend"] in ("DOWN", "TURN"): fl.append(f"{nm}: 주도 세력 매도")
            out.append(ck("스마트머니(1·3개월)", "둘 다 매집 지속·정체 · 주도 세력 매도 아님", " / ".join(vs), not fl, " · ".join(fl)))
        return out

    rows = []
    for r in top:
        vs = {L: verdict(L, r) for L in LETTERS}
        chk = {}
        for L in LETTERS:
            try:
                P_ = PRM(L); d_ = diag.get((runs[L][0], r["code"])) if L in runs else None
                chk[L] = chk_A(P_, r, d_) if L == "A" else chk_C(P_, r, d_) if L == "C" else chk_D(P_, r)
            except Exception as ex:
                log(f"- 체크표 오류 {L} {r['code']}: {str(ex)[:120]}"); chk[L] = []
            bad = [z["lab"] for z in chk[L] if z["ok"] is False]
            if vs[L]["k"] not in ("buy", "pick", "off"):
                if bad: vs[L] = {**vs[L], "k": "fail", "fails": bad, "n": len(bad), "t": " · ".join(bad[:3])}
                elif chk[L] and all(z["ok"] is not False for z in chk[L]) and vs[L]["k"] != "fail": vs[L] = {**vs[L], "fails": [], "n": 0}
            vs[L].pop("v", None)
        rows.append({"code": r["code"], "name": r["name"], "chg": round(f(r["chg"]) or 0, 2), "close": f(r["close"]), "open": f(r["open"]), "high": f(r["high"]),
                     "amt": f(r["trade_amount"]), "mc": f(r["market_cap"]), "sector": sec.get(r["code"]), "s": vs, "chk": chk,
                     "caught": r["code"] in allbuy or any(v["k"] == "buy" for v in vs.values()), "by": sorted(set(allbuy.get(r["code"], [])))})

    # ⑤ 오늘 산 종목의 조건표(매수 이유) · 오늘 매도 내역 (2026-12-05) — 화면: 전략별로 매수·매도 종목과 조건표
    extra = sorted({b["code"] for b in bought if b["code"] not in codes})
    prow = {}
    if bought:
        allc = sorted({b["code"] for b in bought})
        cur.execute("""select p.code, s.name, p.open, p.high, p.close, p.change_pct::float chg, p.trade_amount, p.market_cap
                       from daily_price p join stocks s on s.code=p.code where p.trade_date=%s and p.code = any(%s)""", (D, allc))
        prow = {r["code"]: r for r in cur.fetchall()}
    if extra:   # 상위 20 밖에서 산 종목도 같은 방식으로 조건표를 만들 수 있게 보조 자료를 더 불러온다
        cur.execute("select strategy_id, code, stage, fails, v, best_at, pass_at, pass_px from auto_diag where trade_date=%s and code = any(%s)", (D, extra))
        for r in cur.fetchall(): diag[(r["strategy_id"], r["code"])] = r
        cur.execute("""select distinct on (code) code, close, ma60, ma120 from v_screener where code = any(%s) and trade_date < %s order by code, trade_date desc""", (extra, D))
        for r in cur.fetchall(): scr0[r["code"]] = r
        for w in smx:
            cur.execute("select code, st from smx_state where win=%s and code = any(%s)", (w, extra))
            for r in cur.fetchall(): smx[w][r["code"]] = r["st"]
        cur.execute("""select code, trade_date::text d, open::float o, high::float h, low::float l, close::float c, volume::float v, trade_amount::float a, weight_per_share::float w
                       from daily_price where code = any(%s) and trade_date >= (%s::date - 130) and trade_date < %s::date order by code, trade_date""", (extra, D, D))
        for x in cur.fetchall():
            if (x["v"] or 0) > 0 and datetime.date.fromisoformat(x["d"]).weekday() < 5: H.setdefault(x["code"], []).append(x)
        cur.execute("select code, win, st, lead_nm, lead_trend from smx_state where win in ('21','63') and code = any(%s)", (extra,))
        for x in cur.fetchall(): smrows.setdefault(x["code"], []).append(x)
    def reasons_table(b):   # A·C·D 가 아닌 전략: 선정 사유 문장과 주문 직전 확인값을 조건표 모양으로
        out = []
        for z in b.get("reasons") or []:
            z = str(z); head, sep, rest = z.partition(":")
            out.append(ck(head.strip()[:24] if sep and len(head) <= 24 else "매수 근거", "", (rest if sep and len(head) <= 24 else z).strip(), True))
        c2 = b.get("chk") or {}
        if (c2.get("cttr") or {}).get("v") is not None: out.append(ck("체결강도(주문 직전)", f"{f(c2['cttr'].get('min')):g}% 이상" if f(c2["cttr"].get("min")) else "", f"{f(c2['cttr']['v']):.0f}%", True))
        if (c2.get("openRise") or {}).get("v") is not None: out.append(ck("시가 대비 상승(주문 직전)", f"+{f(c2['openRise'].get('max')):g}% 이하" if f(c2["openRise"].get("max")) else "", f"{f(c2['openRise']['v']):+.1f}%", True))
        return out
    for b in bought:
        r = prow.get(b["code"]); tab = None
        try:
            if b["letter"] in LETTERS and r:
                P_ = (strat.get(b["sid"]) or {}).get("params") or {}; d_ = diag.get((b["sid"], b["code"]))
                tab = chk_A(P_, r, d_) if b["letter"] == "A" else chk_C(P_, r, d_) if b["letter"] == "C" else chk_D(P_, r)
        except Exception as ex:
            log(f"- 매수 조건표 오류 {b['letter']} {b['code']}: {str(ex)[:120]}")
        b["tab"] = tab or reasons_table(b)
        b["tabKind"] = "chk" if tab else "reasons"
    # 오늘 매도: paper_fills(side=sell) — 오늘 산 종목이면 그 전략, 아니면 가장 최근에 그 종목을 산 전략 기록으로 주인을 찾는다
    sold = []
    try:
        cur.execute("""select f.code, f.price::float price, f.qty, f.realized::float realized, f.reason, f.sid, f.ts, to_char(f.ts at time zone 'Asia/Seoul','HH24:MI') hm, o.name
                       from paper_fills f left join paper_orders o on o.id=f.order_id
                       where f.side='sell' and (f.ts at time zone 'Asia/Seoul')::date = %s order by f.ts""", (D,))
        fills = cur.fetchall()
        # 2026-12-23: 주인 = 체결에 남은 전략 id(sid). 없으면 바로 앞 매수 체결의 sid·주문 출처. 매수가 = 매도가 − 실현손익 ÷ 수량(엔진이 쓴 평균단가와 같음)
        lets = {sid: L for L, sid, _ in runs_all}
        today_buy = {(b["sid"], b["code"]) for b in bought}
        for fl in fills:
            code = fl["code"]; sid = fl["sid"]
            if not sid:
                cur.execute("""select coalesce(f.sid, substring(o.origin from '^auto:(.+)$')) sid from paper_fills f left join paper_orders o on o.id=f.order_id
                               where f.code=%s and f.side='buy' and f.ts<=%s order by f.ts desc limit 1""", (code, fl["ts"]))
                h = cur.fetchone(); sid = h and h["sid"]
            st = strat.get(sid) or {}
            avg = fl["price"] - fl["realized"] / float(fl["qty"]) if fl["price"] and fl["realized"] is not None and fl["qty"] else None
            sold.append({"letter": lets.get(sid) or (st.get("params") or {}).get("letter") or "·", "sid": sid, "sname": st.get("name") or ("직접 매매" if not sid else sid), "code": code, "name": fl.get("name") or code,
                         "qty": fl["qty"], "price": fl["price"], "avg": round(avg, 2) if avg else None, "pct": round((fl["price"] / avg - 1) * 100, 2) if avg and avg > 0 else None,
                         "realized": fl["realized"], "reason": fl["reason"], "at": fl["hm"], "today": (sid, code) in today_buy})
        nm_need = [x["code"] for x in sold if x["name"] == x["code"]]
        if nm_need:
            cur.execute("select code, name from stocks where code = any(%s)", (nm_need,)); nmm = {r["code"]: r["name"] for r in cur.fetchall()}
            for x in sold: x["name"] = nmm.get(x["code"], x["name"])
    except Exception as ex:
        log(f"- 매도 내역 오류: {str(ex)[:160]}")
    log(f"- 오늘 매도 {len(sold)}건 · 산 종목 조건표 {sum(1 for b in bought if b.get('tab'))}/{len(bought)}")

    # ④-2 A·C 가 놓친 종목의 당일 시간봉 분석(2026-12-04): 어떻게 올랐는지(갭·시가 직후 급등·특정 시간 점프·완만 상승)와 시간대별 전일 대비 경로
    #      intraday_hourly 는 최근 5거래일만 보관 — 시간봉이 없는 날짜는 hourly 를 비워 둠(화면에서 숨김)
    hmiss = [r for r in rows if not any(r["s"][L]["k"] == "buy" for L in ("A", "C"))]
    hb = {}
    if hmiss:
        cur.execute("select code, hour, open::float o, high::float h, low::float l, close::float c, volume::float v from intraday_hourly where trade_date=%s and code = any(%s) order by code, hour",
                    (D, [r["code"] for r in hmiss]))
        for x in cur.fetchall(): hb.setdefault(x["code"], []).append(x)
    nh = 0
    for r in hmiss:
        bars = [b for b in hb.get(r["code"], []) if (b["c"] or 0) > 0 and b["hour"] <= 19]
        if not bars or not r.get("close") or not r.get("chg") or r["chg"] <= -99: continue
        prev = r["close"] / (1 + r["chg"] / 100); op = bars[0]["o"] if bars[0]["hour"] == 9 and bars[0]["o"] else (r.get("open") or prev)
        pp = lambda v: round((v / prev - 1) * 100, 2)
        path = [{"h": b["hour"] + 1, "o": b["o"], "c": b["c"], "p": pp(b["c"]), "hi": pp(b["h"]), "lo": pp(b["l"])} for b in bars]   # h = 봉 끝 시각(9시 봉 → 10)
        gap = round((op / prev - 1) * 100, 2); r1 = round((bars[0]["c"] / op - 1) * 100, 2) if bars[0]["hour"] == 9 and op else None
        reg = [x for x in path if x["h"] <= 16]          # 정규장(~15:30) 봉만으로 유형 판정
        steps, last = [], op
        for x in reg:
            steps.append((x["h"], round((x["c"] - last) / prev * 100, 2))); last = x["c"]   # 한 시간 봉의 전일 대비 %p 상승폭(첫 봉은 시가 기준)
        jmp = max(steps, key=lambda t: t[1]) if steps else None
        tot = round(r["chg"] - gap, 2)                  # 시가 이후 오른 폭(전일 대비 %p)
        if gap >= 3: typ, ico = "갭 출발", "갭"
        elif r1 is not None and r1 >= 5: typ, ico = "시가 직후 급등", "급등"
        elif jmp and jmp[1] >= 5 and tot > 0 and jmp[1] / tot >= 0.5: typ, ico = f"{jmp[0]-1}~{jmp[0]}시 점프", "점프"
        else: typ, ico = "완만 상승", "완만"
        at = {x["h"]: x["p"] for x in path}
        r["hourly"] = {"type": typ, "ico": ico, "gap": gap, "r1": r1, "jump": jmp[1] if jmp else None, "jumpAt": jmp[0] if jmp else None, "tot": tot,
                       "p10": at.get(10), "p11": at.get(11), "p12": at.get(12), "p13": at.get(13), "path": path, "n": len(path)}
        nh += 1
    log(f"- 시간봉 분석 {nh}/{len(hmiss)}종목(A·C 모두 못 산 종목)")

    # ⑤ 탈락 원인 집계(못 잡은 종목 기준, 전략별)
    cnt = {}
    for row in rows:
        if row["caught"]: continue
        for L, v in row["s"].items():
            labs = [z["lab"] for z in (row.get("chk") or {}).get(L, []) if z["ok"] is False] or [norm_fail(s) for s in (v.get("fails") or [])]
            for x in set(labs):
                cnt.setdefault(L, {}); cnt[L][x] = cnt[L].get(x, 0) + 1
    fails = {L: sorted(([k, n] for k, n in c.items()), key=lambda t: -t[1])[:8] for L, c in cnt.items()}
    near = sorted([{"code": r["code"], "name": r["name"], "chg": r["chg"], "L": L, "fails": v.get("fails")} for r in rows if not r["caught"]
                   for L, v in r["s"].items() if v["k"] == "fail" and v.get("n") == 1 and not any(z["ok"] is None for z in (r.get("chk") or {}).get(L, []))], key=lambda x: -x["chg"])[:10]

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
            "nBuy": len(bought), "nDb": n_db, "nDiag": n_diag,
            "hTypes": {t: sum(1 for r in rows if (r.get("hourly") or {}).get("ico") == t) for t in ("갭", "급등", "점프", "완만")}}
    payload = {"date": D, "summary": summ, "top": rows, "bought": bought, "sold": sold, "fails": fails, "near": near, "outside": outside, "outsideErr": out_err,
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
