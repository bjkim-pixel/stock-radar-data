# -*- coding: utf-8 -*-
"""무게수·종가베팅 종합 맨 위 "주도 업종 신호 흐름"(2026-12-22) → wt_story 1행.
숫자·날짜·판정은 전부 코드가 계산하고, 제미나이 플래시는 그 사실을 이어 '설명 문장'만 쓴다(하루 1번 호출, 사실이 그대로면 건너뜀).
보안주 분석(안랩·지니언스·엑스게이트)에서 배운 보는 순서:
  ① 주식무게수 = 등락률 × 회전율이라 순매수가 아님 → 그날 누가 샀는지 따로 본다
  ② 첫 신호 뒤 누적으로 외국인·기관이 발행주식의 몇 %를 가져갔는지, 개인이 받아낸 것인지 본다
  ③ 시가갭 날은 시가→종가가 버텼는지와 외국인+기관 방향을 함께 본다 · 같은 날 여러 종목에 신호가 뜨면 버틴 종목과 밀린 종목을 가른다
묶음 순위는 화면·자동매매와 같은 relay-server/lead-board.js 를 그대로 실행한다. 제미나이가 준 자료에 없는 숫자·날짜, 매수·매도 방향이 뒤집힌 문장은 버린다.
--dry: 저장 안 함 · --force: 사실이 같아도 AI 다시"""
import os, sys, json, re, time, hashlib, subprocess, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-flash-latest"
TOP, PER, GAP_DAYS, WT_DAYS, GAP_MIN = 3, 4, 31, 62, 5      # 업종 3개 · 업종당 4종목 · 화면 기본(1개월·5%↑)과 같은 갭 기준 · 무게수는 2개월
WHO = (("foreign_net", "외국인"), ("inst_net", "기관"), ("individual_net", "개인"), ("pe_net", "사모"), ("inv_trust_net", "투신"), ("pension_net", "연기금"), ("fin_inv_net", "금융투자"))
OUT = []
def log(m): print(m, flush=True); OUT.append(str(m))

def groups(B):
    js = """const {lbCalc}=require(process.argv[1]);let s='';process.stdin.on('data',c=>s+=c).on('end',()=>{const B=JSON.parse(s),r=lbCalc(B,null,B.themes,null);
      const g=r.groups||r.g||r.G;console.log(JSON.stringify(g.filter(o=>o.rk<=3).map(o=>({id:o.id,name:o.name,mine:o.mine,rk:o.rk,st:o.st,rs:o.rs,m:o.x.map(x=>x.c)}))))})"""
    p = subprocess.run(["node", "-e", js, os.path.join(HERE, "relay-server", "lead-board.js")], input=json.dumps(B), capture_output=True, text=True, timeout=60)
    if p.returncode: raise RuntimeError("순위 계산 실패: " + p.stderr[-300:])
    return json.loads(p.stdout)[:TOP]

def verdict(c):
    """첫 신호 뒤 누적(발행주식 대비 %)으로 붙이는 판정 — AI가 아니라 고정 규칙"""
    f, i = c["f"], c["i"]
    if c["l3"] <= -0.5: tail = " · 최근 3일 매도 우세"
    elif c["l3"] >= 0.5: tail = " · 최근 3일 매수 우세"
    else: tail = ""
    if f <= -2 and i >= 2: k = "외국인 물량을 기관이 받음"
    elif i <= -2 and f >= 2: k = "기관 물량을 외국인이 받음"
    elif f + i >= 2: k = "외국인·기관이 모으는 중"
    elif f + i <= -2: k = "외국인·기관이 빠지는 중"
    else: k = "뚜렷한 주인 없음"
    return k + tail

def facts(cur, B, G):
    d = datetime.date.fromisoformat(B["d"]); codes = sorted({c for g in G for c in g["m"]}); r1 = lambda v: None if v is None else round(float(v), 1)
    cur.execute("select code, rk, trade_date, w from record_wt where code = any(%s) and trade_date between %s and %s", (codes, d - datetime.timedelta(WT_DAYS), d))
    EV = {}
    for c, rk, t, w in cur.fetchall(): EV.setdefault(c, []).append(dict(t="W", rk=rk, d=t, v=round(float(w) * 100)))
    cur.execute("select code, trade_date, gap_pct, oc_pct from gap_open where code = any(%s) and gap_pct between %s and 30 and trade_date between %s and %s order by code, gap_pct desc, trade_date desc",
                (codes, GAP_MIN, d - datetime.timedelta(GAP_DAYS), d))
    n = {}
    for c, t, g, oc in cur.fetchall():
        n[c] = n.get(c, 0) + 1
        if n[c] <= 2: EV.setdefault(c, []).append(dict(t="G", rk=n[c], d=t, v=r1(g), oc=r1(oc)))
    pick = {}
    for g in G:
        L = [c for c in g["m"] if c in EV]
        L.sort(key=lambda c: (len({e["t"] for e in EV[c]}), max(e["d"] for e in EV[c]), len(EV[c])), reverse=True); pick[g["id"]] = L[:PER]
    use = sorted({c for L in pick.values() for c in L})
    cur.execute(f"""select p.code, p.trade_date, p.close, p.change_pct, p.volume, p.trade_amount, p.market_cap, {','.join('f.' + k for k, _ in WHO)} from daily_price p
                    left join daily_flow f on f.code=p.code and f.trade_date=p.trade_date where p.code = any(%s) and p.trade_date between %s and %s and p.close > 0 order by 1, 2""", (use, d - datetime.timedelta(WT_DAYS + 10), d))
    P = {}
    for r in cur.fetchall(): P.setdefault(r[0], []).append(r[1:])
    out = []
    for g in G:
        S = []
        for c in pick[g["id"]]:
            R = P.get(c) or []; ix = {r[0]: i for i, r in enumerate(R)}; ev = sorted([e for e in EV[c] if e["d"] in ix], key=lambda e: (e["d"], e["t"] != "W"))
            if not ev or R[-1][0] != d or not R[-1][5]: continue
            i0 = ix[ev[0]["d"]]; now = float(R[-1][1]); sh = float(R[-1][5]) / now
            pct = lambda rows, k: sum(float(r[6 + k] or 0) / (float(r[4]) / float(r[3])) for r in rows if r[3] and r[4]) / sh * 100
            E = []
            for e in ev:
                r = R[ix[e["d"]]]; net = {nm: round(float(r[6 + k] or 0) / 1e8) for k, (_, nm) in enumerate(WHO)}; i = ix[e["d"]]
                has = any(r[6 + k] is not None for k in range(3))
                E.append(dict(d=str(e["d"]), t=e["t"], rk=e["rk"], v=e["v"], oc=e.get("oc"), chg=r1(r[2]), net=net if has else None,
                              r5=r1((float(R[i + 5][1]) / float(r[1]) - 1) * 100) if i + 5 < len(R) else None))
            since = R[i0:]; last = R[-1]
            s = dict(c=c, n=B["st"][c][0], ev=E, days=len(since), p=r1((now / float(R[i0 - 1][1]) - 1) * 100) if i0 else None, f=r1(pct(since, 0)), i=r1(pct(since, 1)), u=r1(pct(since, 2)),
                     l3=r1(pct(R[-3:], 0) + pct(R[-3:], 1)), last={nm: round(float(last[6 + k] or 0) / 1e8) for k, (_, nm) in enumerate(WHO)}, chg=r1(last[2]))
            s["k"] = verdict(s); S.append(s)
        out.append(dict(id=g["id"], name=g["name"], mine=g["mine"], rk=g["rk"], st=g["st"], rs=r1(g["rs"]), s=S))
    return out

# ── AI ──────────────────────────────────────────────────────────────
md = lambda x: f"{int(x[5:7])}/{int(x[8:10])}"
buy = lambda nm, v: f"{nm} {abs(v)}억 {'순매수' if v > 0 else '순매도'}"
def say(g):
    """AI에 주는 사실 문장 — 부호 대신 '순매수/순매도'로 풀어 써서 방향을 헷갈리지 않게"""
    L = [f"업종 {g['name']}: 20일 시장 대비 {g['rk']}위, {g['st']}거래일째 상위권"]
    for s in g["s"]:
        L.append(f"[{s['n']}] 첫 신호 뒤 {s['days']}거래일, 주가 {s['p']}%. 발행주식 대비 누적: 외국인 {s['f']}%, 기관 {s['i']}%, 개인 {s['u']}%. 판정: {s['k']}. 마지막 날({s['chg']}%): "
                 + ", ".join(buy(k, v) for k, v in s["last"].items() if abs(v) >= 5))
        for e in s["ev"]:
            nm = f"주식무게수 {e['rk']}위(무게 {e['v']}%)" if e["t"] == "W" else f"시가갭 {e['rk']}위(갭 +{e['v']}%, 시가에서 종가까지 {e['oc']}%)"
            L.append(f"  {md(e['d'])} {nm}, 그날 등락 {e['chg']}%" + ", " + (", ".join(buy(k, v) for k, v in (e["net"] or {}).items() if abs(v) >= 5) or "5억 이상 움직인 주체 없음") + (f", 5거래일 뒤 {e['r5']}%" if e["r5"] is not None else ""))
    return "\n".join(L)

BAD = re.compile(r"외인|쌍끌이|추천|사세요|파세요|매수하(세요|시)|매도하(세요|시)|목표가|확실|반드시|보장")
NUM = r"\d[\d,]*\.?\d*"
def check(t, src):
    """준 자료에 없는 숫자·날짜, 방향이 뒤집힌 수급 문장이면 이유를 돌려줌"""
    if BAD.search(t): return "권유 표현"
    ds = set(re.findall(r"\d{1,2}/\d{1,2}", src))
    for m in re.findall(r"\d{1,2}/\d{1,2}", t):
        if m not in ds: return "없는 날짜 " + m
    nums = {float(x.replace(",", "").rstrip(".")) for x in re.findall(NUM, src)} | {1, 2, 3, 5, 20}
    body = re.sub(r"\d{1,2}/\d{1,2}", " ", t)
    for x in re.findall(NUM, body):
        v = float(x.replace(",", "").rstrip("."))
        if not any(abs(v - q) <= max(.06, q * .012) for q in nums): return "없는 숫자 " + x
    real = {}
    for w, a, b in re.findall(r"(외국인|기관|개인|사모|투신|연기금|금융투자) (\d+)억 순(매수|매도)", src): real.setdefault((w, a), set()).add(b)
    for w, a, b in re.findall(r"(외국인|기관|개인|사모|투신|연기금|금융투자)[^\d,.]{0,8}([\d,]+)억\s*원?[을를어치]*\s*(순?매수|순?매도|사들|샀|사며|팔)", t):
        k = "매수" if b[-2:] == "매수" or b in ("사들", "샀", "사며") else "매도"; z = real.get((w, a.replace(",", "")))
        if not z or k not in z: return f"방향·주체 불일치 {w} {a}억 {b}"
    return ""

def turned(t, evs):
    """날짜 한 줄 설명이 그날 그 종목의 실제 수급과 반대로 말하면 이유를 돌려줌. evs = {종목명: 그날 순매수 억}"""
    W = "외국인|기관|개인|사모|투신|연기금|금융투자"; pos = sorted((t.find(n), n) for n in evs if n in t)
    if not pos: return "그날 신호 종목 이름 없음"
    for j, (a, n) in enumerate(pos):
        seg = t[a:pos[j + 1][0] if j + 1 < len(pos) else len(t)]; net = evs[n] or {}
        for ws, b in re.findall(rf"((?:{W})(?:(?:[·,과와]|이|은|도|\s)*(?:{W}))*)(?:(?!{W})[^·,]){{0,14}}?(순매수|순매도|매수|매도|샀|사고|사며|사들|받|팔)", seg):
            up = b in ("순매수", "매수", "샀", "사고", "사며", "사들", "받")
            for w in re.findall(W, ws):
                v = net.get(w, 0)
                if (up and v <= -3) or (not up and v >= 3): return f"{n} {w} 방향 반대({v}억)"
    return ""

def gemini(prompt):
    import requests
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}}
    def others():
        """혼잡할 때 대신 부를 다른 버전의 플래시(라이트·이미지·음성용 제외, 새 버전부터)"""
        try: L = requests.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": KEY, "pageSize": 200}, timeout=30).json().get("models") or []
        except Exception: return []
        N = [x["name"].split("/")[-1] for x in L if "generateContent" in (x.get("supportedGenerationMethods") or [])]
        N = sorted({n for n in N if re.fullmatch(r"gemini-\d+(\.\d+)?-flash(-preview[\w-]*)?", n)}, reverse=True); log("- 다른 플래시: " + (", ".join(N) or "없음")); return N[:3]
    plan = [MODEL, MODEL, "?", MODEL, "gemini-flash-lite-latest"]; i = -1
    while plan:
        m = plan.pop(0); i += 1
        if m == "?": plan = others() + plan; continue
        try: r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent", params={"key": KEY}, json=body, timeout=180)
        except requests.RequestException as ex: log(f"- 연결 오류({m}) {type(ex).__name__}"); time.sleep(10); continue      # 예외 문구에는 키가 든 주소가 섞일 수 있어 종류만 남김
        if r.status_code == 200:
            j = r.json(); u = j.get("usageMetadata") or {}; t = "".join(p.get("text", "") for p in ((j.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [] if not p.get("thought"))
            log(f"- {m}: 입력 {u.get('promptTokenCount')} / 출력 {u.get('candidatesTokenCount')} 토큰")
            try: return json.loads(re.sub(r"^```(json)?|```$", "", t.strip())), m
            except ValueError: log("- 답이 JSON이 아님")
        else:
            log(f"- {m} HTTP {r.status_code} {r.text[:200]}")
            if r.status_code not in (404, 429, 500, 502, 503, 504): break
        time.sleep(min(20 * (i + 1), 60))
    raise RuntimeError("제미나이 응답 없음")

def story(G):
    A = [g for g in G if g["s"]]; SRC = {g["name"]: say(g) for g in A}
    p = f"""너는 한국 주식 수급을 쉽게 설명하는 해설자다. 아래는 지금 강한 업종과 그 안에서 '주식무게수'·'시가갭(종가베팅)' 신호가 난 종목의 사실이다. 업종마다 신호가 어떤 순서로 이어졌고 누가 사고팔았는지를 날짜순으로 간략히 설명하라.

읽는 법(반드시 지켜라)
- 주식무게수는 등락률×회전율이라 그날 손바뀜이 컸다는 뜻이지 순매수가 아니다. 그래서 그날 누가 샀는지를 함께 말한다.
- 첫 신호 뒤 외국인·기관의 발행주식 대비 누적이 늘었으면 모으는 중, 줄었고 개인이 늘었으면 개인이 받아낸 것이다.
- 시가갭 날은 시가에서 종가까지 버텼는지와 외국인·기관 방향을 함께 본다. 같은 날 여러 종목에 신호가 뜨면 버틴 종목과 밀린 종목을 비교한다.

출력은 JSON: {{"groups":[{{"name":"업종 이름 그대로","head":"한 줄 결론","flow":"흐름 설명","tl":[{{"d":"12/3","t":"그날의 의미"}}],"watch":"앞으로 확인할 것"}}]}}
- head: 35자 이내. flow: 2~3문장, 170자 이내. 어느 종목에서 시작해 어디로 옮겨 갔는지와 지금 물량을 쥔 쪽을 말한다.
- tl: 신호가 난 날짜만, 업종마다 중요한 날 3~6개를 날짜순으로. t는 55자 이내, 종목명을 넣고 산 쪽·판 쪽을 말한다. 같은 날 신호가 난 종목은 한 줄에 합친다.
- watch: 55자 이내. 조건을 확인하자는 말만 하고 사라거나 팔라는 말은 하지 않는다.
- 자료에 있는 숫자와 날짜만 그대로 쓴다. 새로 더하거나 빼거나 반올림하지 않는다. 뉴스·실적 등 자료에 없는 이유를 지어내지 않는다.
- '대형주'·'지주사'처럼 자료에 없는 분류나 배경 설명을 붙이지 않는다. 종목명은 줄이지 않고 그대로 쓴다.
- '외인'·'쌍끌이'·'음봉' 같은 은어 대신 '외국인'·'함께 샀습니다'·'시가보다 내려 마감했습니다'처럼 쓴다. 문장은 모두 '~습니다'로 끝맺는다.
- 한국어 존댓말, 쉬운 말. 과장·추천·예측 금지.

""" + "\n\n".join(SRC.values())
    R, m = gemini(p); O = {}; bad = 0
    for v in R.get("groups") or []:
        nm = str(v.get("name", "")).strip(); src = SRC.get(nm)
        if not src: continue
        o = {}
        for k, mx in (("head", 60), ("flow", 320), ("watch", 110)):
            t = str(v.get(k) or "").strip(); e = check(t, src) if t else "빈 값"
            if not e and len(t) <= mx: o[k] = t
            else: bad += 1; log(f"- 버림 {nm}/{k}: {e or '너무 김'} | {t[:90]}")
        ds = {md(e["d"]) for g in A if g["name"] == nm for s in g["s"] for e in s["ev"]}; o["tl"] = {}
        for x in v.get("tl") or []:
            dd, t = str(x.get("d", "")).strip(), str(x.get("t", "")).strip(); m2 = re.search(r"(\d{1,2})[/.-](\d{1,2})$", dd); dd = f"{int(m2[1])}/{int(m2[2])}" if m2 else dd
            e = check(t, src) if t else "빈 값"
            if dd not in ds: e = e or "신호 없는 날 " + dd
            e = e or turned(t, {s["n"]: x2["net"] for g in A if g["name"] == nm for s in g["s"] for x2 in s["ev"] if md(x2["d"]) == dd})
            if not e and len(t) <= 110: o["tl"][dd] = t
            else: bad += 1; log(f"- 버림 {nm}/{dd}: {e or '너무 김'} | {t[:90]}")
        O[nm] = o
    log(f"- AI 문장: 업종 {len(O)}/{len(A)} · 버림 {bad}")
    return O, m

def main():
    import psycopg2
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(); cur.execute("set statement_timeout='60s'")
    cur.execute("select payload from lead_board where id=1"); B = cur.fetchone()[0]
    G = facts(cur, B, groups(B)); key = hashlib.sha1(json.dumps(G, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    log(f"# 주도 업종 신호 흐름 {B['d']}"); [log("\n" + say(g)) for g in G]
    cur.execute("select payload from wt_story where id=1"); r = cur.fetchone(); old = r[0] if r else {}
    ai = old.get("ai") if old.get("key") == key and "lite" not in str(old.get("model")) and "--force" not in sys.argv else None; model = old.get("model") if ai else None
    if ai: log("- 사실이 그대로라 AI 문장을 그대로 씀")
    elif KEY and any(g["s"] for g in G):
        try: ai, model = story(G)
        except Exception as ex: log(f"- ⚠ AI 실패: {type(ex).__name__} {str(ex)[:120]} (표와 날짜는 그대로 저장)"); ai, model = (old.get("ai"), old.get("model")) if old.get("key") == key else (None, None)
    pl = dict(d=B["d"], key=key, g=G, ai=ai, model=model); log("\n" + json.dumps(ai, ensure_ascii=False, indent=1))
    if "--dry" in sys.argv: return
    cur.execute("insert into wt_story(id,d,payload,updated_at) values (1,%s,%s,now()) on conflict (id) do update set d=excluded.d, payload=excluded.payload, updated_at=now()", (B["d"], json.dumps(pl, ensure_ascii=False))); con.commit()
    log(f"- 저장 {len(json.dumps(pl, ensure_ascii=False))//1024}KB")

if __name__ == "__main__":
    try: main()
    finally: open("wt_story_report.md", "w", encoding="utf-8").write("\n".join(OUT) + "\n")
