# -*- coding: utf-8 -*-
"""글로벌 주도주 레이더 2단계 — 제미나이 플래시가 '왜'와 '연결'만 맡는다(2026-12-22). 숫자·단계 판정은 426_lead_radar.py.
  ① 이유: 강한 미국 테마와 새로 출발한 한국 종목이 오르는 이유(구글 검색 근거 필수 — 출처 없는 줄은 버림)
  ② 연결 제안: 아직 한국과 연결 안 된 미국 테마에 맞는 한국 종목(우리 DB 종목만 제안 표에 저장, BJ 승인 전에는 계산에 쓰지 않음)
  ③ 반대 의견: 후보마다 틀릴 수 있는 이유 한 줄(준 숫자만 사용 — 없는 숫자를 쓰면 버림)
하루 최대 3번 호출. 이미 만든 부분은 건너뛴다(--force 로 다시). 실패해도 레이더 화면은 그대로 나온다."""
import os, sys, json, re, time, datetime
import requests

KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-flash-latest"
OUT = []
def log(m): print(m, flush=True); OUT.append(str(m))

def gemini(prompt, search=False):
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2}}
    if search: body["tools"] = [{"google_search": {}}]
    else: body["generationConfig"]["responseMimeType"] = "application/json"
    r = None
    for i, m in enumerate([MODEL, MODEL, "gemini-flash-lite-latest"]):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", params={"key": KEY}, json=body, timeout=180)
        except requests.RequestException as ex:
            log(f"- 연결 오류({m}) {type(ex).__name__}"); time.sleep(10); continue      # 예외 문구에는 키가 든 주소가 섞일 수 있어 종류만 남김
        if r.status_code == 200:
            c = (r.json().get("candidates") or [{}])[0]; u = r.json().get("usageMetadata") or {}
            t = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts") or [] if not p.get("thought"))
            log(f"- {m}{' 검색' if search else ''}: 입력 {u.get('promptTokenCount')} / 출력 {u.get('candidatesTokenCount')} 토큰")
            if t.strip(): return t, c.get("groundingMetadata") or {}, m
        else:
            log(f"- {m} HTTP {r.status_code} {r.text[:200]}")
            if r.status_code not in (429, 500, 502, 503, 504): break
        time.sleep(15 * (i + 1))
    raise RuntimeError("제미나이 응답 없음")

def lines(text, gm, n):
    """'|' 로 나눈 줄 + 그 줄을 뒷받침하는 검색 출처"""
    ch = [(c.get("web") or {}) for c in gm.get("groundingChunks") or []]; out = []
    for ln in text.splitlines():
        ln = re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", ln.strip().strip("`*- ")); p = [x.strip().strip("*") for x in ln.split("|")]
        if len(p) != n: continue
        src = []
        for s in gm.get("groundingSupports") or []:
            for q in ((s.get("segment") or {}).get("text") or "").splitlines():
                q = q.strip().strip("`*- ")
                if len(q) >= 8 and (q in ln or ln in q):
                    for k in s.get("groundingChunkIndices") or []:
                        w = ch[k] if k < len(ch) else {}
                        if str(w.get("uri", "")).startswith("https://") and w.get("title") not in [x[0] for x in src]: src.append([str(w.get("title"))[:60], w["uri"]])
        out.append((p, src[:3]))
    return out

def reasons(D, today):
    T = D["themes"]; on = {s["etf"] for s in D["sectors"] if s.get("st") == "both"}
    th = (T[:6] + [t for t in T[6:] if t["t"] in on])[:8]; st = [r for r in D["st"]["start"]][:6]
    ask = [f"{t['t']}: 미국 {t['n']} 테마 ETF ({t['t']}), S&P 500 대비 1개월 {t['x21']}%p, 3개월 {t['x63']}%p" for t in th]
    ask += [f"{r['c']}: 한국 종목 {r['n']} ({r['s']}), 1개월 {r['m1']}%, 신호일 {r.get('sd')}" for r in st]
    p = f"""오늘은 {today}이다. 아래 미국 테마와 한국 종목이 최근 1개월 동안 오른 이유를 구글 검색으로 최신 기사에서 찾아라.
{chr(10).join(ask)}

출력은 대상마다 정확히 한 줄, 다른 말은 쓰지 마라. 형식:
식별자|구분|이유
- 식별자: 위 목록의 콜론 앞 값 그대로
- 구분: '지속'(실적·수주·정책·예산처럼 이어질 재료), '단발'(하루짜리 뉴스·루머), '불명'(이유를 확인 못함) 중 하나
- 이유: 한국어 존댓말 한 문장, 80자 이내. 검색한 기사에 나온 사실만 쓰고 날짜나 회사 이름을 넣어라. 못 찾으면 구분을 '불명'으로 하고 이유에 '확인되지 않았습니다'라고 써라. 추측하지 마라."""
    t, gm, m = gemini(p, True); ok = {x.split(":")[0] for x in ask}; R = {}
    for (i, k, why), src in lines(t, gm, 3):
        if i in ok and k in ("지속", "단발") and src: R[i] = dict(k=k, t=why[:160], src=src)
    log(f"- 이유: 요청 {len(ask)} · 출처 있는 답 {len(R)}")
    return R

def mapping(D, cur, today):
    cur.execute("select distinct etf from lead_theme_map"); done = {r[0] for r in cur.fetchall()}
    T = [t for t in D["themes"] if not t["kr"] and t["t"] not in done and max(t["x21"] or 0, t["x63"] or 0) > 3 and not t["t"].startswith("XL")][:4]
    if not T: return None
    cur.execute("select s.name, s.code from stocks s where s.security_type='STOCK' and exists (select 1 from daily_price p where p.code=s.code and p.trade_date=%s)", (D["d"],))
    U = dict(cur.fetchall()); O = {}
    p = f"""오늘은 {today}이다. 아래 미국 테마에서 실제 매출이나 확정된 사업이 있는 한국 상장사를 구글 검색으로 찾아라.
{chr(10).join(f"{t['t']}: {t['n']}" for t in T)}

먼저 아래 '우리 종목'에서 고르고, 테마마다 최대 6개를 적어라. 목록에 없지만 대표적인 한국 상장사는 테마마다 최대 3개까지 추가로 적어도 된다.
이름만 비슷하거나 소문으로 묶인 종목은 빼라. 근거를 기사나 공시에서 못 찾으면 적지 마라.
우리 종목: {', '.join(sorted(U))}

출력은 종목마다 정확히 한 줄, 다른 말은 쓰지 마라. 형식:
테마티커|종목명|관련 사업 근거(한국어 존댓말 한 문장, 70자 이내)"""
    t, gm, m = gemini(p, True); ok = {x["t"] for x in T}; n = 0; got = set()
    for (e, nm, why), src in lines(t, gm, 3):
        if e not in ok or not src: continue
        if nm in U:
            cur.execute("insert into lead_theme_map(etf,code,name,reason,src) values (%s,%s,%s,%s,%s) on conflict do nothing", (e, U[nm], nm, why[:160], json.dumps(src, ensure_ascii=False))); n += cur.rowcount; got.add(e)
        else: O.setdefault(e, []).append([nm[:30], why[:160], src]); got.add(e)
    if got:                                       # 답이 온 실행에서 못 찾은 테마만 '없음' 표시(호출이 이상하면 다음에 다시 시도)
        for e in ok - got: cur.execute("insert into lead_theme_map(etf,code,name,status) values (%s,'-','없음','none') on conflict do nothing", (e,))
    log(f"- 연결 제안: 테마 {sorted(ok)} · DB 종목 {n} · DB 밖 {sum(map(len, O.values()))}")
    return O

def views(D):
    A = [(k, r) for k in ("start", "go", "wait", "warn") for r in D["st"][k][:14]]; rows, nums = [], {}
    KO = dict(start="출발", go="진행", wait="대기", warn="경고")
    for k, r in A:
        x = dict(코드=r["c"], 종목=r["n"], 업종=r["s"], 단계=KO[k], 하루=r["d1"], 한달=r["m1"], 신호뒤=r.get("since"), 고가까지=r["hi"], 거래대금배수=r["ax"],
                 수급20일억=dict(외국인=r["fl"]["frn"], 연기금=r["fl"]["pen"], 투신=r["fl"]["itr"], 사모=r["fl"]["pe"], 개인=r["fl"]["ind"]), 미국테마강함=r["us"], 경고사유=r.get("why") or [])
        rows.append(x); nums[r["c"]] = {float(v.replace(",", "")) for v in re.findall(r"\d[\d,]*\.?\d*", json.dumps({a: b for a, b in x.items() if a != "코드"}, ensure_ascii=False))}
    p = f"""아래는 주도주 후보의 숫자다. 종목마다 '이 후보가 틀릴 수 있는 가장 큰 이유'를 한 문장으로 써라.
규칙: 준 숫자만 근거로 써라. 뉴스·실적 등 자료에 없는 내용과 새로 계산한 숫자는 금지. 한국어 존댓말, 45자 이내. 매수·매도 권유 금지. 종목마다 다른 핵심을 짚어라.
출력은 JSON: {{"views":[{{"code":"6자리","t":"문장"}}]}}
{json.dumps(rows, ensure_ascii=False)}"""
    t, _, m = gemini(p); R = {}; bad = 0
    for v in json.loads(re.sub(r"^```(json)?|```$", "", t.strip())).get("views") or []:
        c, s = str(v.get("code", "")), str(v.get("t", "")).strip()
        if c not in nums or not s: continue
        s2 = re.sub(r"(5|20|60)일|1개월|한 달|3개월", "", s)
        if all(any(abs(float(z.replace(",", "")) - q) <= max(.51, q * .02) for q in nums[c]) for z in re.findall(r"\d[\d,]*\.?\d*", s2)): R[c] = s[:90]
        else: bad += 1
    log(f"- 반대 의견: {len(R)}/{len(A)} · 자료에 없는 숫자로 버림 {bad}")
    return R

def main():
    import psycopg2
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(); force = "--force" in sys.argv
    cur.execute("select to_regclass('public.lead_theme_map') is not null")
    if not cur.fetchone()[0]:
        cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "427_lead_ai.sql"), encoding="utf-8").read()); con.commit()
    cur.execute("select d, payload, ai from lead_radar order by d desc limit 2"); rows = cur.fetchall()
    d, D, ai = rows[0]; prev = (rows[1][2] if len(rows) > 1 else None) or {}; ai = {} if force else (ai or {})
    if not KEY: log("- GEMINI_API_KEY 없음 — 건너뜀"); return
    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date().isoformat()
    # 이유: 미국 기준일과 새 출발 종목이 같으면 다시 부르지 않음
    rk = D["us_d"] + "|" + ",".join(sorted(r["c"] for r in D["st"]["start"][:6])); vk = str(d) + "|" + str(sum(r["p"] or 0 for k in D["st"] for r in D["st"][k])) + ",".join(sorted(r["c"] for k in D["st"] for r in D["st"][k]))
    ai.setdefault("why", prev.get("why") or {}); ai.setdefault("whyK", prev.get("whyK")); ai.setdefault("out", prev.get("out") or {})
    def step(nm, f):
        try: f()
        except Exception as ex: con.rollback(); log(f"- ⚠ {nm} 실패: {type(ex).__name__} {str(ex)[:120]}")
    def a():
        if ai.get("whyK") != rk: ai["why"] = {**{k: v for k, v in ai["why"].items() if not k.isdigit()}, **reasons(D, today)}; ai["whyK"] = rk; ai["whyD"] = today
    def b():
        o = mapping(D, cur, today)
        if o is not None: ai["out"] = {**ai["out"], **o}; con.commit()
    def c():
        if ai.get("viewK") != vk: ai["view"] = views(D); ai["viewK"] = vk
    step("이유", a); step("연결 제안", b); step("반대 의견", c)
    cur.execute("update lead_radar set ai=%s, updated_at=now() where d=%s", (json.dumps(ai, ensure_ascii=False), d)); con.commit()

if __name__ == "__main__":
    try: main()
    finally: open("lead_ai_report.md", "w", encoding="utf-8").write("\n".join(OUT) + "\n")
