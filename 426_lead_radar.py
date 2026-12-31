# -*- coding: utf-8 -*-
"""글로벌 주도주 레이더(2026-12-22) — 미국에서 강한 테마 → 한국 업종 → 출발하는 종목.
  python 426_lead_radar.py              최근 거래일 계산(하루 여러 번 돌려도 같은 날짜를 다시 씀)
  python 426_lead_radar.py --backfill   과거 신호를 전부 재현해 lead_signal 에 src='hist' 로 저장
규칙(검증한 값 — 바꾸면 추천 성적과 기준이 달라짐):
  미국 강함 = 테마 ETF 의 1개월(21일) 또는 3개월(63일) 수익률이 SPY 보다 높고 18개 업종 중 5위 안
  신호     = 종가 60일 최고 + 거래대금 직전 20일 평균 2배↑ + 30억↑ + 그 업종이 미국 강함
  출발     = 직전 20거래일에 신호가 없던 첫 신호 / 재신호 = 20일 안에 있었지만 3일 이상 끊겼다가 다시 나온 신호
시점: 한국 t일 판정에는 t일보다 앞선 날짜의 미국 종가만 쓴다(미래 자료 사용 방지). 수익률은 다음 거래일 시가 매수 기준.
"""
import os, sys, json, math, datetime
import numpy as np, pandas as pd

MAP = {"보안": ["BUG"], "반도체": ["SOXX"], "방산": ["SHLD"], "우주항공": ["SHLD"], "전력/에너지": ["NUKZ", "VOLT"], "2차전지": ["LIT"], "IT/플랫폼": ["IGV"],
       "금융": ["XLF"], "증권": ["XLF"], "화학/소재": ["XLB"], "통신": ["XLC"], "소비재": ["XLY"], "엔터·미디어": ["XLC"], "화장품": ["XLP"],
       "조선/해운": ["BOAT"], "바이오": ["XLV", "ARKG"], "로봇": ["HUMN"], "기계": ["XLI"], "부동산": ["XLRE"]}
THEMES = {"BUG": "사이버보안", "SOXX": "반도체", "SHLD": "방산 테크", "NUKZ": "원자력", "VOLT": "전력화", "LIT": "리튬·배터리", "IGV": "소프트웨어",
          "BOAT": "글로벌 해운", "ARKG": "유전체", "HUMN": "휴머노이드", "AIS": "AI 슈퍼사이클", "HYDR": "수소", "SKYY": "클라우드", "ZAP": "미국 전력화",
          "DRNZ": "드론", "TAN": "태양광", "PHO": "수자원", "NCLD": "네오클라우드", "LYTE": "광학·포토닉스", "GASZ": "가스발전·터빈",
          "RACK": "데이터센터 공급망", "QTUP": "양자컴퓨팅", "DRAM": "메모리", "NASA": "우주 혁신", "OZEM": "비만치료제", "CAPA": "AI 커패시터·MLCC",
          "XLF": "금융", "XLV": "헬스케어", "XLE": "에너지", "XLI": "산업재", "XLY": "경기소비재", "XLP": "필수소비재", "XLB": "소재",
          "XLU": "유틸리티", "XLC": "커뮤니케이션", "XLRE": "부동산"}
TOP, LIQ, AMTX, GAP = 5, 30.0, 2.0, 20
FLOWS = ["frn", "pen", "itr", "pe", "ind"]

def al(s, days):
    """미국 시계열 → 한국 거래일: t일보다 앞선 마지막 미국 값"""
    ix = np.searchsorted(s.index.values.astype(str), np.asarray(days).astype(str), side="left") - 1
    v = s.values
    return pd.Series([v[i] if i >= 0 else np.nan for i in ix], index=days)

def fix_split(g):
    """분할이 과거 값에 반영 안 된 ETF 를 계산할 때만 보정(하루 ±40% 넘는 정수비 변화)"""
    for k in g:
        if str(k).startswith("^"): continue
        r = g[k] / g[k].shift(1)
        for d in r.index[(r < .6) | (r > 1.7)]:
            q = 1 / r[d]
            q = round(q) if q > 1 else 1 / round(1 / q)
            g.loc[g.index < d, k] /= q
    return g

def compute(P, sec, g, tmap=None):
    """P: {o,c,amt(억),cap(억),frn,itr,pen,pe,ind(억)} 날짜×종목, sec: 종목→업종, g: 미국 종가(날짜×티커)
    tmap: {좁은 테마 ETF: [승인한 종목]} — 테마 강도가 18개 업종의 5위 선을 넘으면 강함으로 봄"""
    C = P["c"].ffill(limit=5); O = P["o"]; A = P["amt"]; cap = P["cap"].ffill(limit=5); days = C.index
    ret = C.pct_change(fill_method=None).where(lambda x: x.abs() < .31)
    I = (1 + ret.T.groupby(sec).mean().T.fillna(0)).cumprod(); M = (1 + ret.mean(axis=1).fillna(0)).cumprod()
    secs = [s for s in MAP if s in I]
    spy = g["SPY"]
    rs = lambda e, n: (g[e] / g[e].shift(n) - spy / spy.shift(n)) * 100
    ux = {n: pd.DataFrame({s: al(sum(rs(e, n) for e in MAP[s]) / len(MAP[s]), days) for s in secs}) for n in (21, 63)}
    rk = {n: ux[n].rank(axis=1, ascending=False) for n in ux}
    on = ((rk[21] <= TOP) & (ux[21] > 0)) | ((rk[63] <= TOP) & (ux[63] > 0))
    exp = lambda f: pd.DataFrame({c: f[sec[c]] for c in C if sec[c] in f}, index=days).reindex(columns=C.columns)
    us = exp(on).fillna(False).astype(bool)
    a20 = A.rolling(20, min_periods=15).mean()
    brk = (C >= C.rolling(60, min_periods=55).max()) & (A >= AMTX * a20.shift(1)) & (A >= LIQ)
    was = lambda x, k: x.astype(float).shift(1).rolling(k, min_periods=1).max().fillna(0) > 0
    raw = brk & us; new = raw & ~was(raw, GAP); re_ = raw & was(raw, GAP) & ~was(raw, 3)
    # 승인한 좁은 테마: 업종 신호(검증·성적의 기준)는 그대로 두고, 업종 신호가 아닌 날만 테마 신호로 따로 붙임
    via = pd.DataFrame(None, index=days, columns=C.columns, dtype=object); tnow = {}; tv = {}; ust = us & False
    top = lambda f: f.apply(lambda r: r.dropna().nlargest(TOP).iloc[-1] if r.notna().sum() >= TOP else np.nan, axis=1)
    if tmap:
        cut = {n: top(ux[n]) for n in ux}
        cn = {n: sorted((sum(float(rs(e, n).iloc[-1]) for e in MAP[s]) / len(MAP[s]) for s in secs), reverse=True)[TOP - 1] for n in ux}
        for e, codes in tmap.items():
            if e not in g: continue
            v = tv[e] = {n: al(rs(e, n), days) for n in ux}; o = ((v[21] >= cut[21]) & (v[21] > 0)) | ((v[63] >= cut[63]) & (v[63] > 0))
            z = {n: float(rs(e, n).iloc[-1]) for n in ux}; tnow[e] = any(z[n] >= cn[n] and z[n] > 0 for n in z)
            for c in codes:
                if c in C: ust[c] |= o; via.loc[(o & ~us[c]).values & via[c].isna().values, c] = e
        rt = brk & ust & ~us; al2 = raw | rt; new = new | (rt & ~was(al2, GAP)); re_ = re_ | (rt & was(al2, GAP) & ~was(al2, 3))
    s20 = lambda k: P[k].fillna(0).rolling(20, min_periods=15).sum()
    inst = s20("itr") + s20("pen") + s20("pe")
    # 지금 상태(화면용): 가장 최근 미국 종가까지 써서 다음 거래일에 볼 업종을 정함 — 지난 신호 판정에는 쓰지 않음
    un = {n: pd.Series({s: sum(float(rs(e, n).iloc[-1]) for e in MAP[s]) / len(MAP[s]) for s in secs}) for n in (21, 63)}
    on_now = ((un[21].rank(ascending=False) <= TOP) & (un[21] > 0)) | ((un[63].rank(ascending=False) <= TOP) & (un[63] > 0))
    return dict(un=un, on_now=on_now, fresh=str(g.index[-1]) >= str(days[-1]), C=C, O=O, A=A, cap=cap, days=days, I=I, M=M, secs=secs, ux=ux, rk=rk, on=on, us=us, a20=a20, raw=raw,
                new=new, re=re_, via=via, tv=tv, tnow=tnow, tmap=tmap or {}, inst20=inst / cap * 100, frn20=s20("frn") / cap * 100,
                ma20=C.rolling(20).mean(), hi60=C.rolling(60, min_periods=55).max(), mkt_ok=M > M.rolling(60, min_periods=40).mean())

def num(v, n=1):
    try:
        v = float(v)
        return round(v, n) if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None

def signals(K, names, sec):
    C, O, days = K["C"], K["O"], K["days"]; n = len(days); out = []
    nxt = O.shift(-1).where(lambda x: x > 0)
    F = {h: ((C.shift(-h) / nxt - 1) * 100).where(lambda x: x.abs() < 600) for h in (5, 20, 60)}
    B = {h: f.mean(axis=1) for h, f in F.items()}
    for kind in ("new", "re"):
        for i, d in enumerate(days):
            for c in C.columns[K[kind].values[i]]:
                v = K["via"][c].iat[i]; v = v if isinstance(v, str) else None
                u = K["tv"][v] if v else {n_: K["ux"][n_][sec[c]] for n_ in (21, 63)}
                out.append(dict(d=str(d), code=c, name=names.get(c, c), sector=sec[c], kind=kind, close=num(C[c].iat[i], 0),
                    us21=num(u[21].iat[i]), us63=num(u[63].iat[i]), inst20=num(K["inst20"][c].iat[i], 2),
                    frn20=num(K["frn20"][c].iat[i], 2), amt_x=num(K["A"][c].iat[i] / K["a20"][c].iat[i - 1] if i else None),
                    mkt_ok=bool(K["mkt_ok"].iat[i]), via=v, entry=num(nxt[c].iat[i], 0),
                    **{f"r{h}": num(F[h][c].iat[i], 2) for h in F}, **{f"m{h}": num(B[h].iat[i], 2) for h in F}))
    return out

def stages(K, P, names, sec, warn):
    """마지막 거래일의 종목 단계"""
    C, days = K["C"], K["days"]; i = len(days) - 1; L = {"start": [], "go": [], "wait": [], "warn": []}
    first_in = {}
    for c in C:
        px, ma = C[c].iat[i], K["ma20"][c].iat[i]
        if not px > 0 or not K["cap"][c].iat[i] > 0: continue
        w = lambda k, n: float(P[k][c].iloc[-n:].fillna(0).sum())
        sig = [j for j in range(max(0, i - 60), i + 1) if K["new"][c].iat[j] or K["re"][c].iat[j]]
        lo = (C[c] < K["ma20"][c]).values
        def ended(j):                                # 신호 뒤 20일선 아래에 6일 이상 머문 적이 있으면 그 추세는 끝난 것
            n_ = 0
            for x in lo[j + 1:]:
                n_ = n_ + 1 if x else 0
                if n_ > 5: return True
            return False
        sig = [j for j in sig if not ended(j)]
        below = 0
        while below <= i and C[c].iat[i - below] < K["ma20"][c].iat[i - below]: below += 1
        inst, fr, cap = K["inst20"][c].iat[i], K["frn20"][c].iat[i], K["cap"][c].iat[i]
        r = dict(c=c, n=names.get(c, c), s=sec[c], p=num(px, 0), d1=num((px / C[c].iat[i - 1] - 1) * 100), m1=num((px / C[c].iat[i - 21] - 1) * 100) if i >= 21 else None,
                 hi=num((px / K["hi60"][c].iat[i] - 1) * 100), ax=num(K["A"][c].iat[i] / K["a20"][c].iat[i - 1]), a=num(K["A"][c].iat[i], 0),
                 i20=num(inst, 2), f20=num(fr, 2), fl={k: num(w(k, 20), 0) for k in FLOWS}, f5={k: num(w(k, 5), 0) for k in FLOWS},
                 hot=bool(i >= 21 and px / C[c].iat[i - 21] > 1.5), us=bool(K["on_now"].get(sec[c], False) or any(K["tnow"].get(e) and c in v for e, v in K["tmap"].items())), tm=[THEMES.get(e, e) for e, v in K["tmap"].items() if c in v], wc=warn.get(c))
        if sig:
            j = sig[-1]; f0 = j
            for x in reversed(sig):              # 이번 상승의 첫 출발일(재신호가 이어진 묶음)
                if f0 - x <= 40: f0 = x
                if K["new"][c].iat[x]: break
            e = K["O"][c].iat[j + 1] if j < i else None
            r.update(sd=str(days[j]), k="re" if K["re"][c].iat[j] else "new", ago=i - j, d0=str(days[f0]),
                     since=num((px / e - 1) * 100) if e and e > 0 else None, sp=num(C[c].iat[j], 0))
            why = []
            if below: why.append(f"20일선 아래 {below}일째")
            if w("pen", 5) <= -10 and w("pen", 5) / cap * 100 < -.1 and w("ind", 5) > 0: why.append(f"연기금 5일 {w('pen', 5):,.0f}억 순매도 · 개인이 받음")
            if warn.get(c) in ("02", "03"): why.append("투자경고" if warn[c] == "02" else "투자위험")
            r["why"] = why
            L["warn" if why else "start" if i - j <= 2 else "go"].append(r)
        elif r["us"] and inst > 0 and px >= K["hi60"][c].iat[i] * .9 and K["a20"][c].iat[i] >= LIQ:
            L["wait"].append(r)
    for s in set(sec.values()):                                       # 선발: 업종에서 최근 40일 안에 가장 먼저 출발
        A = [r for k in ("start", "go", "warn") for r in L[k] if r["s"] == s and r.get("d0")]
        if len(A) > 1:
            m = min(r["d0"] for r in A)
            for r in A:
                if r["d0"] == m: r["lead"] = True
    L["start"].sort(key=lambda r: (r["ago"], -(r["i20"] or 0))); L["go"].sort(key=lambda r: r["ago"])
    L["warn"].sort(key=lambda r: r["ago"]); L["wait"].sort(key=lambda r: -(r["i20"] or 0))
    return L

def payload(K, P, names, sec, g, warn, asia, idx):
    i = len(K["days"]) - 1; d = str(K["days"][i]); C = K["C"]; I, M = K["I"], K["M"]
    chg = lambda s, n: num((s.iat[-1] / s.iat[-1 - n] - 1) * 100) if len(s) > n else None
    above = (C > K["ma20"]).where(C.notna() & K["ma20"].notna())
    S = []
    for s in sorted(set(sec.values())):
        cs = [c for c in C if sec[c] == s and C[c].iat[i] > 0]
        if len(cs) < 3: continue
        x = dict(s=s, n=len(cs), k5=num(((I[s].iat[i] / I[s].iat[i - 5]) - (M.iat[i] / M.iat[i - 5])) * 100), k21=num(((I[s].iat[i] / I[s].iat[i - 21]) - (M.iat[i] / M.iat[i - 21])) * 100),
                 br=num(above[cs].iloc[-1].mean() * 100, 0), f5={k: num(P[k][cs].iloc[-5:].sum().sum(), 0) for k in FLOWS}, f20={k: num(P[k][cs].iloc[-20:].sum().sum(), 0) for k in FLOWS},
                 cap=num(K["cap"][cs].iloc[i].sum(), 0), **{f"a{n}": chg(I[s], n) for n in (1, 5, 21)},
                 m=[[c, names.get(c, c), num((C[c].iat[i] / C[c].iat[i - 1] - 1) * 100), num(K["A"][c].iat[i], 0),
                     num((C[c].iat[i] / C[c].iat[i - 21] - 1) * 100), num(P["frn"][c].iloc[-20:].sum(), 0), num(P["itr"][c].iloc[-20:].sum() + P["pen"][c].iloc[-20:].sum() + P["pe"][c].iloc[-20:].sum(), 0)] for c in cs])      # 화면이 장중 시세로 오늘 업종 등락을 다시 계산할 때 쓰는 구성 종목: 코드·이름·하루%·거래대금억·1개월%·외국인 20일억·연기금+투신+사모 20일억
        if s in K["secs"]:
            o = [bool(v) for v in K["on"][s].values] + ([bool(K["on_now"][s])] if K["fresh"] else []); run = 0
            while run < len(o) and o[-1 - run] == o[-1]: run += 1
            x.update(etf="·".join(MAP[s]), u21=num(K["un"][21][s]), u63=num(K["un"][63][s]), on=o[-1], run=run)
            x["st"] = ("both" if x["k21"] > 3 else "us") if o[-1] else ("kr" if x["k21"] > 3 else "none")
        S.append(x)
    T = []
    for t, nm in THEMES.items():
        if t not in g: continue
        s = g[t].dropna(); q = g["SPY"].reindex(s.index)
        if len(s) < 25: continue
        e = lambda n: num((s.iat[-1] / s.iat[-1 - n] - q.iat[-1] / q.iat[-1 - n]) * 100) if len(s) > n else None
        T.append(dict(t=t, n=nm, d1=chg(s, 1), a5=chg(s, 5), a21=chg(s, 21), x5=e(5), x21=e(21), x63=e(63), hi=bool(s.iat[-1] >= s.iloc[-60:].max()), kr=[k for k, v in MAP.items() if t in v], ap=len(K["tmap"].get(t, [])), on=K["tnow"].get(t)))
    T.sort(key=lambda r: -max(r["x21"] if r["x21"] is not None else -99, (r["x63"] if r["x63"] is not None else -99) / 2))
    L = stages(K, P, names, sec, warn)
    for k in L: L[k] = L[k][:40]
    return dict(d=d, us_d=str(g["SPY"].dropna().index[-1]), mkt_ok=bool(K["mkt_ok"].iat[i]), mkt21=num((M.iat[i] / M.iat[i - 21] - 1) * 100), idx=idx, asia=asia, themes=T, sectors=S, st=L)

# ─────────────────────────────── DB ───────────────────────────────
# 2026-12-23: Supabase 전송량 절감 — 주가·미국 지수는 저장본(px_cache)으로 바뀐 날짜만 받음.
# 조회문 글자를 날마다 같게 하려고 기간을 "오늘 - N일"로 넉넉히 잡아 받은 뒤, 원래 조건(lo~hi)으로 걸러 원래 조회와 같은 줄을 만듦.
# 백필(--backfill)이거나 필요한 기간이 창보다 길면 원래 조회 그대로.
PX_SQL = """select p.code, {d}, p.open, p.close, round(p.trade_amount/1e8,1), round(p.market_cap/1e8),
        round(f.foreign_net/1e8,1), round(f.inv_trust_net/1e8,1), round(f.pension_net/1e8,1), round(f.pe_net/1e8,1), round(f.individual_net/1e8,1)
        from daily_price p join stocks s on s.code=p.code and s.security_type='STOCK' left join daily_flow f on f.code=p.code and f.trade_date=p.trade_date
        where {w} and p.close>0 and extract(isodow from p.trade_date)<6"""
US_SQL = "select substr(symbol,4), {d}, close from global_series_daily where symbol like 'US:%%' and {w}"
PX_WIN, US_WIN = 260, 420          # 달력 일수(150거래일 ≈ 225일, 미국 지수는 그보다 130일 앞까지)

def _cache_ok(back, start, win):
    return back <= 150 and os.environ.get("PX_CACHE", "1") != "0" and start > datetime.date.today() - datetime.timedelta(days=win - 2)

def px_rows(cur, lo, hi, back):
    if _cache_ok(back, lo, PX_WIN):
        from px_cache import fetch_rows
        _, rows = fetch_rows(cur, "lead_radar_px", PX_SQL.format(d="p.trade_date as d", w=f"p.trade_date > current_date - {PX_WIN}"), date_col="d")
        return [(r[0], r[1].isoformat()) + tuple(r[2:]) for r in rows if lo <= r[1] <= hi]
    cur.execute(PX_SQL.format(d="p.trade_date::text", w="p.trade_date between %s and %s"), (lo, hi))
    return cur.fetchall()

def us_rows(cur, lo, back):
    st = lo - datetime.timedelta(days=130)
    if _cache_ok(back, st, US_WIN):
        from px_cache import fetch_rows
        _, rows = fetch_rows(cur, "lead_radar_us", US_SQL.format(d="trade_date", w=f"trade_date > current_date - {US_WIN}"), sort_key=lambda r: r[1])
        return [(r[0], r[1].isoformat(), r[2]) for r in rows if r[1] >= st]
    cur.execute(US_SQL.format(d="trade_date::text", w="trade_date >= %s::date - 130") + " order by 2", (lo,))
    return cur.fetchall()

def load(cur, back):
    cur.execute("select trade_date from (select trade_date, count(*) n from daily_flow where trade_date > current_date - %s group by 1) x where n >= 300 order by 1 desc limit %s", (back * 2, back))
    days = [r[0] for r in cur.fetchall()]; lo, hi = min(days), max(days)
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    if hi == now.date() and now.hour * 60 + now.minute < 15 * 60 + 45: hi = sorted(days)[-2]      # 장중 값은 쓰지 않음
    D = pd.DataFrame(px_rows(cur, lo, hi, back), columns=["code", "d", "o", "c", "amt", "cap", "frn", "itr", "pen", "pe", "ind"])
    for k in D.columns[2:]: D[k] = pd.to_numeric(D[k])
    P = {k: D.pivot_table(index="d", columns="code", values=k, dropna=False) for k in D.columns[2:]}
    P = {k: v.reindex(columns=P["c"].columns, index=P["c"].index) for k, v in P.items()}
    from px_cache import fetch_static
    _, rows = fetch_static(cur, "lead_stocks", "select s.code, s.name, coalesce(o.sector_override, s.sector_krx) from stocks s left join sector_override o using(code) where s.security_type='STOCK'")
    names = {c: n for c, n, _ in rows}; sec = {c: s or "-" for c, _, s in rows}
    cur.execute("select payload from my_themes where id='all'")           # 내 테마 이름이 업종 이름과 같으면 내 테마 우선
    r = cur.fetchone()
    for t in ((r[0] or {}).get("themes") or []) if r else []:
        if t.get("name") in MAP:
            for c in t.get("codes") or []: sec[c] = t["name"]
    sec = {c: sec.get(c, "-") for c in P["c"].columns}
    g = pd.DataFrame(us_rows(cur, lo, back), columns=["s", "d", "c"]); g.c = g.c.astype(float)
    g = fix_split(g.pivot_table(index="d", columns="s", values="c").sort_index().ffill(limit=5))
    return P, names, sec, g

def extra(cur, d):
    cur.execute("select code, warn_cls from market_warn where snap_date=(select max(snap_date) from market_warn where snap_date<=%s) and warn_cls in ('01','02','03')", (d,))
    warn = dict(cur.fetchall())
    cur.execute("""select m, sec, r21::float, n from (
        select m, sec, avg(c1/nullif(c0,0)-1)*100 r21, count(*) n from (
          select case when u.code like '%%.T' then 'JP' when u.code like '%%.HK' then 'HK' else 'CN' end m, coalesce(u.sector_std,u.sector) sec, u.code,
            (array_agg(p.close order by p.trade_date desc))[1] c1, (array_agg(p.close order by p.trade_date desc))[22] c0
          from us_master u join us_daily p using(code) where not u.is_etf and (u.code like '%%.T' or u.code like '%%.HK' or u.code like '%%.SS' or u.code like '%%.SZ')
            and p.trade_date > current_date - 60 and p.close>0 group by 1,2,3) a where c0 is not null group by 1,2) b where n>=2 and sec is not null order by m, r21 desc""")
    asia = {}
    for m, s, r, n in cur.fetchall(): asia.setdefault(m, []).append([s, num(r), n])
    idx = []
    for nm, q_ in (("코스피", "select index_close from market_daily where market='KOSPI' and trade_date<=%s order by trade_date desc limit 64"),
                   ("코스닥", "select index_close from market_daily where market='KOSDAQ' and trade_date<=%s order by trade_date desc limit 64")):
        cur.execute(q_, (d,)); idx.append((nm, [float(x[0]) for x in cur.fetchall() if x[0]]))
    for nm, s in (("S&P 500", "US:^GSPC"), ("나스닥", "US:^IXIC"), ("일본 닛케이", "IX:N225"), ("중국 CSI300", "IX:CSI300"), ("홍콩 항셍", "IX:HSI")):
        cur.execute("select close from global_series_daily where symbol=%s order by trade_date desc limit 64", (s,)); idx.append((nm, [float(x[0]) for x in cur.fetchall()]))
    p = lambda v, n: num((v[0] / v[n] - 1) * 100) if len(v) > n else None
    return warn, asia, [dict(n=nm, v=num(v[0], 2), d1=p(v, 1), m1=p(v, 21), m3=p(v, 63)) for nm, v in idx if v]

def has_map(cur):
    cur.execute("select to_regclass('public.lead_theme_map') is not null"); return cur.fetchone()[0]

COLS = "d code name sector kind src close us21 us63 inst20 frn20 amt_x mkt_ok via entry r5 r20 r60 m5 m20 m60".split()
def main():
    import psycopg2, psycopg2.extras
    bf = "--backfill" in sys.argv
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(); cur.execute("set statement_timeout='170s'")
    cur.execute("select to_regclass('public.lead_radar') is not null")
    if not cur.fetchone()[0]:
        cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "426_lead_radar.sql"), encoding="utf-8").read()); con.commit()
    P, names, sec, g = load(cur, 400 if bf else 150)
    cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "427_lead_ai.sql"), encoding="utf-8").read()) if not has_map(cur) else None
    cur.execute("select etf, array_agg(code) from lead_theme_map where status='approved' group by 1"); tmap = dict(cur.fetchall())
    K = compute(P, sec, g, {} if bf else tmap); d = str(K["days"][-1]); S = signals(K, names, sec)
    warn, asia, idx = extra(cur, d)
    pl = payload(K, P, names, sec, g, warn, asia, idx)
    js = json.dumps(pl, ensure_ascii=False, allow_nan=False)
    cur.execute("insert into lead_radar(d,payload,updated_at) values (%s,%s,now()) on conflict (d) do update set payload=excluded.payload, updated_at=now()", (d, js))
    cur.execute("delete from lead_radar where d < %s::date - 120", (d,))
    if bf:
        rows = [{**s, "src": "hist"} for s in S]
        cur.execute("delete from lead_signal where src='hist'")
    else:
        cur.execute("delete from lead_signal where d=%s and src='live'", (d,))                      # 같은 날 다시 돌면 최신 수급으로 교체
        rows = [{**s, "src": "live"} for s in S if s["d"] == d]
    if rows:
        psycopg2.extras.execute_values(cur, f"insert into lead_signal({','.join(COLS)}) values %s on conflict (d,code) do nothing", [[r[k] for k in COLS] for r in rows])
    # 이미 기록한 신호의 이후 수익률 채우기(신호 자체는 바꾸지 않음)
    F = {(s["d"], s["code"]): s for s in S}; nxt = K["O"].shift(-1); upd = []
    H = {h: ((K["C"].shift(-h) / nxt.where(nxt > 0) - 1) * 100).where(lambda x: x.abs() < 600) for h in (5, 20, 60)}
    cur.execute("select d::text, code from lead_signal where r60 is null and d >= %s", (str(K["days"][0]),))
    pos = {str(x): i for i, x in enumerate(K["days"])}
    for sd, c in cur.fetchall():
        if sd in pos and c in K["C"]:
            i = pos[sd]; upd.append((sd, c, num(nxt[c].iat[i], 0), *[num(H[h][c].iat[i], 2) for h in H], *[num(H[h].iloc[i].mean(), 2) for h in H]))
    if upd:
        psycopg2.extras.execute_values(cur, """update lead_signal t set entry=v.e::numeric, r5=coalesce(v.a::numeric,t.r5), r20=coalesce(v.b::numeric,t.r20), r60=coalesce(v.c::numeric,t.r60),
            m5=coalesce(v.x::numeric,t.m5), m20=coalesce(v.y::numeric,t.m20), m60=coalesce(v.z::numeric,t.m60), updated_at=now()
            from (values %s) v(d,code,e,a,b,c,x,y,z) where t.d=v.d::date and t.code=v.code""", upd)
    # 추천 성적 요약(화면은 이 묶음만 읽음)
    T = {}
    for h in (5, 20, 60):
        cur.execute(f"""select s_, kind, case when d >= %s::date - 90 then 1 else 0 end, count(*), avg(r{h}), avg(r{h}-m{h}), percentile_cont(0.5) within group (order by r{h}-m{h}),
            avg((r{h}>m{h})::int)*100, sum(r{h}), sum(r{h}-m{h}), sum((r{h}>m{h})::int) from (select *, case when via is null then src else 'theme' end s_ from lead_signal) x where r{h} is not null and m{h} is not null
            group by grouping sets ((s_,kind),(s_,kind,3)) order by 1,2,3""", (d,))
        for src, kind, rec, n, r, x, md, w, *_ in cur.fetchall():
            if rec == 0: continue
            T.setdefault(src, {}).setdefault(kind, {})[f"{h}" if rec is None else f"{h}r"] = [n, num(r), num(x), num(md), num(w, 0)]
    cur.execute("select case when via is null then src else 'theme' end, kind, count(*) from lead_signal group by 1,2")
    for src, kind, n in cur.fetchall(): T.setdefault(src, {}).setdefault(kind, {})["n"] = n
    cur.execute("select d::text, code, name, sector, kind, src, entry::float, r5::float, r20::float, m20::float from lead_signal order by d desc, amt_x desc nulls last limit 40")
    T["recent"] = [list(r) for r in cur.fetchall()]
    pl["track"] = T; js = json.dumps(pl, ensure_ascii=False, allow_nan=False)
    cur.execute("update lead_radar set payload=%s where d=%s", (js, d))
    con.commit()
    msg = f"레이더 {d}(미국 {pl['us_d']}) · 묶음 {len(js)//1024}KB · 강한 업종 {[s['s'] for s in pl['sectors'] if s.get('on')]} · " + " ".join(f"{k}{len(v)}" for k, v in pl["st"].items()) + f" · 신호 저장 {len(rows)} · 수익률 갱신 {len(upd)}"
    print(msg, flush=True)
    open("lead_radar_report.md", "w", encoding="utf-8").write(msg + "\n")

if __name__ == "__main__":
    main()
