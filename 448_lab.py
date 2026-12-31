# -*- coding: utf-8 -*-
"""전략 검증실(2026-12-23 승인) — 원본과 개선판을 주문 없이 나란히 기록하고 lab_board(화면·텔레그램 요약)를 만든다. 매매 설정·주문은 건드리지 않음.
- 매수가 = 그날 종가(실제 전략은 15:10 가격), 비용 왕복 0.4%(세금 0.20% + 수수료 0.03% + 가격 불리 0.17%)
- 확정된 날(오늘 이전, 또는 20:10 이후의 오늘)만 lab_trades 에 기록하고 한번 기록한 매수는 고치지 않음 → 나중에 종목이 추가돼도 지난 기록이 바뀌지 않음
- 화면의 '오늘 후보'는 확정 전 값
사용: SUPABASE_DB_URL=... python 448_lab.py [--dry]"""
import os, sys, re, json, datetime as dt
import numpy as np, pandas as pd

COST, START, SPLIT = 0.4, dt.date(2025, 12, 1), dt.date(2026, 7, 1)
PREF = re.compile(r"우[A-C]?$|\d우[A-C]?\(|우선주"); EXCL = re.compile(r"스팩|ETN|KODEX|TIGER|인버스|레버리지")
# 규칙: (id, 짝, 이름, 매도 방식) · 매도 'cur' = -5% 손절·분할 익절·손절선 올리기 / ('ma', 손절%, 최대 보유일) / ('half', 손절%, 절반 익절%) = 절반 익절 뒤 나머지는 10일선
RULES = {
    "wl": ("당일 주도주", "원본", ("ma", 10, 20)), "wl2": ("당일 주도주", "개선판", ("ma", 10, 0)),
    "nh": ("52주 신고가 돌파", "원본", "cur"), "nh2": ("52주 신고가 돌파", "개선판", ("ma", 10, 0)),
    "ta": ("거래대금 신기록", "원본", "cur"), "ta2": ("거래대금 신기록", "개선판", ("ma", 10, 0)),
    "fl": ("수급 돌파 장중", "원본", "cur"), "fl2": ("수급 돌파 장중", "개선판", ("half", 10, 15))}
LIVE0 = dt.date(2026, 12, 23)   # 이 날 매수분부터 매일 기록(그 전은 소급)
VER = {"fl": 2, "fl2": 2, "wl": 2}   # 규칙을 바꾸면 숫자를 올림 → 그 규칙의 기록만 새로 계산(2: 2026-12-23 승인, 프로그램 순매수 조건 + 개선판 매도 변경 · wl 2: 시총 3조 상한 해제)
PAIRS = [("wl", "wl2", "wl-default", "업종 1~5위 안에서 무게 20위까지, 보유 기간 제한 없음 (원본은 업종 조건을 넣기 전 규칙. 실제 가상매매는 12/24부터 업종 1~5위·무게 10위)"),
         ("nh", "nh2", "newhigh-default", "시장 조건, 업종 1~5위, 무게 20위, 10일선 매도"),
         ("ta", "ta2", "tfamt-default", "시장 조건, 업종 1~5위, 무게 20위, 10일선 매도"),
         ("fl", "fl2", "intraday-default", "시장 조건, 업종 1~5위, +15%에 절반 팔고 나머지는 10일선 매도")]


class Panel:
    """px: (날짜, 코드, 시가, 고가, 저가, 종가, 등락률, 거래량, 거래대금, 시총) · fl: (날짜, 코드, 외국인, 기관) 원 · pg: 프로그램 순매수인 (날짜, 코드) · names/sec: 코드 → 값"""
    def __init__(s, px, fl, names, sec, pg):
        P = pd.DataFrame(px, columns="d code o h l c chg v amt cap".split())
        for k in P.columns[2:]: P[k] = pd.to_numeric(P[k], errors="coerce")
        P["d"] = pd.to_datetime(P.d); P = P[(P.d.dt.dayofweek < 5) & P.code.isin([c for c in names if not PREF.search(names[c]) and not EXCL.search(names[c])])]
        cnt = P[P.c > 0].groupby("d").code.count(); keep = cnt[cnt > 200].index; P = P[P.d.isin(keep)]
        s.days = [x.date() for x in sorted(keep)]; s.codes = sorted(P.code.unique()); s.names, T, N = names, len(s.days), len(s.codes); s.T, s.N = T, N
        g = lambda D, k: D.pivot(index="d", columns="code", values=k).reindex(index=sorted(keep), columns=s.codes).values.astype(float)
        o, h, l, c, chg, v, amt, cap = [g(P, k) for k in "o h l c chg v amt cap".split()]
        c[c <= 0] = np.nan; s.raw, s.chg, s.cap = c, chg, cap; trade = (v > 0) & np.isfinite(c); s.trade = trade
        r = np.full((T, N), np.nan); r[1:] = c[1:] / c[:-1] - 1
        use = np.where(np.isfinite(chg) & (np.abs(chg) < 31), chg / 100, r); use[np.abs(use) > .31] = np.nan
        a = np.nan_to_num(use); a[0] = 0; idx = np.exp(np.cumsum(np.log1p(a), axis=0)); C = np.where(np.isfinite(c), idx, np.nan); last = pd.DataFrame(np.where(np.isfinite(c), c / idx, np.nan)).ffill().values[-1]; C = C * last   # 마지막 종가에 맞춘 수정 종가
        k = C / c; b = lambda x: np.where(x > 0, x, np.nan) * k; O, H, L = b(o), b(h), b(l)
        O = np.where(np.isfinite(O), O, C); H = np.fmax(np.where(np.isfinite(H), H, C), np.fmax(O, C)); L = np.fmin(np.where(np.isfinite(L), L, C), np.fmin(O, C))
        s.O, s.H, s.L, s.C = O, H, L, C; D = pd.DataFrame; ma = lambda n: D(C).rolling(n, min_periods=n).mean().values
        s.M10 = ma(10); M20, M60, M120 = ma(20), ma(60), ma(120)
        ew = np.nanmean(np.where(trade, use, np.nan), axis=1); ew[0] = 0; s.EW = np.cumprod(1 + ew); s.gap = (s.EW / D(s.EW).rolling(20).mean().values[:, 0] - 1) * 100; mk = (s.gap > 0)[:, None]; s.mk = mk[:, 0]
        wt = chg * v / (cap / c) * 100; s.wt = wt; prev = lambda X: np.vstack([np.full((1, N), np.nan), X[:-1]])
        mx = lambda X, n, m: prev(D(X).rolling(n, min_periods=m).max().values)
        def top(K, n, cond=None):
            K = np.where(trade & np.isfinite(K) & (True if cond is None else cond), K, -np.inf); rk = (-K).argsort(axis=1, kind="stable").argsort(axis=1); return (rk < n) & (K > -np.inf)
        nh = top(amt, 10, C >= mx(C, 250, 40)); ta = top(amt, 15, amt > mx(amt, 250, 120)) | top(amt, 15, amt > mx(amt, 20, 20))
        sc = np.array([sec.get(x) or "-" for x in s.codes]); s.sec = sc; U = [u for u in sorted(set(sc)) if u != "-" and (sc == u).sum() >= 5]; s.U = U
        cm = np.cumsum(np.log1p(ew)); z = np.cumsum(np.log1p(np.nan_to_num(np.array([np.nanmean(use[:, sc == u], axis=1) for u in U]).T)), axis=0)
        s.srs = np.full((T, len(U)), np.nan); s.srs[20:] = np.exp(z[20:] - z[:-20]) - np.exp(cm[20:] - cm[:-20])[:, None]; s.rk = np.full((T, N), 99)
        for q, u in enumerate(U): s.rk[20:, sc == u] = ((s.srs[20:] > s.srs[20:, q][:, None]).sum(1) + 1)[:, None]
        t5 = s.rk <= 5; up = trade & (chg > 0) & (chg < 28); ok = up & (amt >= 5e9); s.wrk = np.where(trade & np.isfinite(wt), wt, -1); s.wrk = (-s.wrk).argsort(axis=1, kind="stable").argsort(axis=1) + 1
        F = D(fl, columns="d code f i".split()); F["d"] = pd.to_datetime(F.d); F = F[F.d.isin(keep) & F.code.isin(s.codes)]; F["f"] = pd.to_numeric(F.f); F["i"] = pd.to_numeric(F.i); f, i = g(F, "f"), g(F, "i")
        G = D(pg, columns=["d", "code"]); G["d"] = pd.to_datetime(G.d); G["x"] = 1.0; G = G[G.d.isin(keep) & G.code.isin(s.codes)]; A = (g(G, "x") > 0) & (f > 0) & (i > 0) & (C > M20) & (M20 > M60) & (amt >= 3e10) & (chg > 1) & (chg < 15) & trade; fc = (f + i) / cap
        s.sig = {"wl": top(np.where(up, wt, np.nan), 10) & ok & mk, "wl2": top(np.where(up, wt, np.nan), 20) & ok & mk & t5,
                 "nh": nh, "nh2": nh & mk & ok & t5 & (s.wrk <= 20),
                 "ta": ta & (chg > 0) & (amt >= 1e10) & (C > prev(M60)) & (prev(M60) > prev(M120)), "ta2": ta & mk & ok & t5 & (s.wrk <= 20),
                 "fl": top(np.where(A, fc, np.nan), 5), "fl2": top(np.where(A & mk & t5, fc, np.nan), 5)}

    def exit(s, t0, j, how):
        """종가 매수 → 다음 날부터 판정. 반환 (끝났나, 청산일 번호, 수익률% 비용 전, 최고 수익%, 이유)"""
        O, H, L, C = s.O, s.H, s.L, s.C; px = pk = last = C[t0, j]; left, got, k, held, lt = 1.0, 0.0, 0, 0, t0
        for t in range(t0 + 1, s.T):
            c = C[t, j]
            if not c > 0: continue
            held += 1; last, lt = c, t; g = (pk / px - 1) * 100
            if how == "cur":
                R = 5.0; q = -R if g <= R / 2 else .35 if g >= R else -R + (g - R / 2) * (.35 + R) / (R / 2)
                if k >= 1: q = max(q, .35)
                if k >= 2: q = max(q, R)
                if k >= 3: q = max(q, 2 * R)
                sp = px * (1 + q / 100)
                if k == 3: sp = max(sp, pk * (1 - (3 if g >= 30 else 4 if g >= 15 else 5) / 100))
                if L[t, j] <= sp:
                    x = min(O[t, j], sp); return True, t, (got + left * (x / px - 1)) * 100, (max(pk, O[t, j]) / px - 1) * 100, "손절" if q <= -R + 1e-9 and k == 0 else "올린 손절선"
                for n, (tp, w) in enumerate(((R, .25), (2 * R, .25), (3 * R, .30))):
                    if k == n and H[t, j] >= px * (1 + tp / 100): got += w * (max(O[t, j], px * (1 + tp / 100)) / px - 1); left -= w; k += 1
                pk = max(pk, H[t, j]); continue
            pk = max(pk, H[t, j]); r = (c / px - 1) * 100; kind, st, mh = how
            if kind == "half":
                if k == 0 and H[t, j] >= px * (1 + mh / 100): got, left, k = .5 * (max(O[t, j], px * (1 + mh / 100)) / px - 1), .5, 1
                mh = 0
            why = f"-{st}% 손절" if r <= -st else "10일선 이탈" if c < s.M10[t, j] else f"{mh}거래일" if mh and held >= mh else None
            if why: return True, t, got * 100 + left * r, (pk / px - 1) * 100, why
        return False, lt, (got + left * (last / px - 1)) * 100, (pk / px - 1) * 100, None

    def row(s, v, t, j, src):
        done, x, p, m, why = s.exit(t, j, RULES[v][2]); cap = s.cap[t, j]
        return dict(v=v, d=s.days[t], code=s.codes[j], name=s.names[s.codes[j]], sector=str(s.sec[j]), sec_rk=int(s.rk[t, j]) if s.rk[t, j] < 99 else None, cap_eok=int(cap / 1e8) if np.isfinite(cap) else None, px=float(s.raw[t, j]),
                    status="closed" if done else "open", xd=s.days[x], xpx=round(float(s.C[x, j]), 2), pct=round(float(p) - COST, 2), mkt=round(float(s.EW[x] / s.EW[t] - 1) * 100, 2), mfe=round(float(m), 2), why=why, src=src)

    def ledger(s, old, final, first, redo=()):
        """old: 저장된 행 {(v,d,code): row}. 새 매수는 규칙마다 마지막 기록일 다음 날부터 final 까지(redo 규칙은 처음부터). 반환 (넣을·고칠 행, 전체)"""
        ti = {d: i for i, d in enumerate(s.days)}; cj = {c: i for i, c in enumerate(s.codes)}; allr, chg = dict(old), []
        for k, r in old.items():
            if r["status"] == "open" and r["code"] in cj and r["d"] in ti and s.days[-1] >= r["d"]:
                j, t = cj[r["code"]], ti[r["d"]]; n = s.row(r["v"], t, j, r["src"])
                if n["status"] == "closed" and n["xd"] > final: n.update(status="open", why=None)
                for q in ("d", "px", "sec_rk", "sector", "cap_eok", "name"): n[q] = r[q]
                if any(n[q] != r.get(q) for q in ("status", "xd", "pct", "mkt")): chg.append(n); allr[k] = n
        for v in RULES:
            since = first.get(v); mine = [r for r in allr.values() if r["v"] == v]; busy = {}
            for r in mine: busy[r["code"]] = max(busy.get(r["code"], dt.date(1, 1, 1)), r["xd"] if r["status"] == "closed" else dt.date(9999, 1, 1))
            for t, d in enumerate(s.days):
                if d < START or d > final or (since and d <= since and v not in redo): continue
                for j in np.where(s.sig[v][t])[0]:
                    c = s.codes[j]
                    if busy.get(c, dt.date(1, 1, 1)) >= d: continue
                    r = s.row(v, t, j, "live" if d >= LIVE0 else "past")
                    if r["status"] == "closed" and r["xd"] > final: r.update(status="open", why=None)
                    busy[c] = r["xd"] if r["status"] == "closed" else dt.date(9999, 1, 1); allr[(v, d, c)] = r; chg.append(r)
        return chg, allr


def stat(R):
    C = [r for r in R if r["status"] == "closed"]; p = [float(r["pct"]) for r in C]
    if not p: return dict(n=0, hold=len(R))
    e = [float(r["pct"]) - float(r["mkt"]) for r in C]; w = [x for x in p if x > 0]; l = [x for x in p if x <= 0]; t3 = sorted(p)[:-3]
    f = lambda x: round(float(np.mean(x)), 2) if x else None
    return dict(n=len(p), hold=len(R) - len(p), avg=f(p), ex=f(e), wr=round(100 * len(w) / len(p)), w=f(w), l=f(l), ex3=f(t3), mfe=f([float(r["mfe"]) for r in C]))


def judge(a, b):
    """교체 기준(기획안): 개선판 끝난 거래 30건 이상 · 평균이 원본과 시장보다 높음 · 상위 3건을 빼도 원본보다 높음"""
    if b.get("n", 0) < 30 or a.get("n", 0) < 10: return "wait", f"끝난 거래 {b.get('n', 0)}/30건"
    bad = [t for c, t in ((b["avg"] > a["avg"], "원본보다 낮음"), (b["ex"] > 0, "시장 평균보다 낮음"), ((b["ex3"] if b["ex3"] is not None else -99) > a["avg"], "많이 번 3건을 빼면 원본보다 낮음")) if not c]
    return ("ok", "교체 기준 충족") if not bad else ("no", " · ".join(bad))


def board(s, allr, trips, bought, final):
    ti = {d: i for i, d in enumerate(s.days)}; cj = {c: i for i, c in enumerate(s.codes)}; by = {}
    for r in allr.values(): by.setdefault(r["v"], []).append(r)
    pairs = []
    for a, b, sid, desc in PAIRS:
        o = {"key": b, "sid": sid, "name": RULES[a][0], "desc": desc, "proxy": a == "fl"}
        for k, v in (("a", a), ("b", b)):
            R = by.get(v, []); o[k] = {"p1": stat([r for r in R if r["d"] < SPLIT and r["src"] == "past"]), "p2": stat([r for r in R if r["d"] >= SPLIT and r["src"] == "past"]), "live": stat([r for r in R if r["src"] == "live"])}
        o["verdict"], o["vtext"] = judge(o["a"]["live"], o["b"]["live"])
        o["recent"] = [{k: (str(r[k]) if k in ("d", "xd") else float(r[k]) if k in ("pct", "mkt") else r[k]) for k in ("d", "code", "name", "sector", "status", "xd", "pct", "mkt", "why", "src")} for r in sorted(by.get(b, []), key=lambda r: (r["d"], r["code"]), reverse=True)[:12]]
        pairs.append(o)
    caps = [dict(lab=n, **stat([r for r in by.get("wl2", []) if r["cap_eok"] and lo <= r["cap_eok"] < hi])) for n, lo, hi in (("1조 미만", 0, 1e4), ("1~3조", 1e4, 3e4), ("3~10조", 3e4, 1e5), ("10조 이상", 1e5, 1e9))]
    # 손실 원인: 실제 가상매매(청산 완료)를 산 날 업종 순위와 '10일선으로 팔았다면'으로 나눠 봄
    G = {}
    for x in trips:
        if x["code"] in cj and x["d"] in ti: G.setdefault((x["sid"], x["name"]), []).append(x)
    cause = []
    for (sid, nm), X in G.items():
        q = []
        for x in X:
            t, j = ti[x["d"]], cj[x["code"]]
            if not s.C[t, j] > 0: continue
            e = min(ti.get(x["xd"], s.T - 1), s.T - 1); base = x["px"] / s.raw[t, j]   # 산 가격과 그날 종가의 차이
            r = s.exit(t, j, ("ma", 10, 0)); q.append((x["pct"], (s.EW[e] / s.EW[t] - 1) * 100, s.rk[t, j] <= 5, ((1 + r[2] / 100) / base - 1) * 100 - COST, x["mfe"]))
        if not q: continue
        m = lambda i: round(float(np.mean([z[i] for z in q if z[i] is not None])), 2) if any(z[i] is not None for z in q) else None
        n, lead, act, alt = len(q), round(100 * np.mean([z[2] for z in q])), m(0), m(3)
        why = "거래가 적어 아직 판단 못 함" if n < 10 else "종목 선택: 주도 업종 밖이 많음" if act < 0 and lead < 50 else "매도: 10일선까지 두는 편이 나았음" if alt > act + 1 else "뚜렷한 원인 없음" if act < 0 else "이익 중"
        cause.append(dict(sid=sid, name=nm, n=n, avg=act, mkt=m(1), lead=lead, alt=alt, mfe=m(4), why=why))
    cause.sort(key=lambda x: -x["n"])
    # 오늘 제안 규칙에 걸린 종목과 실제 매수
    t, today = s.T - 1, []
    for j in sorted(np.where(s.sig["wl2"][t])[0], key=lambda j: -s.wt[t, j]):
        c = s.codes[j]; B = bought.get(c) or []
        miss = None if B else "무게 순위가 당일 주도주 기준(10위) 밖" if not s.sig["wl"][t, j] else "하루 5종목 한도이거나 이미 보유"
        today.append(dict(code=c, name=s.names[c], sector=str(s.sec[j]), rk=int(s.rk[t, j]), wrk=int(s.wrk[t, j]), chg=round(float(s.chg[t, j]), 2), cap=int(s.cap[t, j] / 1e8), by=B, miss=miss))
    o = np.argsort(-s.srs[t]); secs = [dict(name=str(s.U[i]), rs=round(float(s.srs[t, i]) * 100, 1)) for i in o[:5]]
    return dict(d=str(s.days[-1]), final=str(final), mk=bool(s.mk[t]), gap=round(float(s.gap[t]), 2), secs=secs, today=today, pairs=pairs, caps=caps, cause=cause, cost=COST, split=str(SPLIT), liveFrom=min((str(r["d"]) for r in allr.values() if r["src"] == "live"), default=None))


def main():
    import psycopg2, psycopg2.extras
    from px_cache import fetch_rows, fetch_static
    here = os.path.dirname(os.path.abspath(__file__)); con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cur = con.cursor(); cur.execute("set statement_timeout='180s'")
    cur.execute(open(os.path.join(here, "448_lab.sql"), encoding="utf-8").read()); con.commit()
    from ddl_once import setup_needed
    q410 = open(os.path.join(here, "410_auto_trips.sql"), encoding="utf-8").read()
    if setup_needed(cur, q410):   # 비용(fee) 칸이 없을 때 한 번만: 왕복 거래·전략 비교 함수 교체
        cur.execute(q410); cur.execute(open(os.path.join(here, "441_auto_compare.sql"), encoding="utf-8").read())
    cur.execute("select refresh_auto_trips()"); con.commit()
    _, R = fetch_static(cur, "lab_stocks", "select s.code, s.name, coalesce(o.sector_override, s.sector_krx) from stocks s left join sector_override o using(code) where s.security_type='STOCK' and s.code in (select code from daily_price where trade_date > current_date - 20)")
    _, px = fetch_rows(cur, "lab_px", "select p.trade_date, p.code, p.open, p.high, p.low, p.close, p.change_pct, p.volume, p.trade_amount, p.market_cap from daily_price p join stocks s on s.code=p.code and s.security_type='STOCK' where p.trade_date >= '2025-09-01'")
    _, fl = fetch_rows(cur, "lab_flow", "select f.trade_date, f.code, f.foreign_net, f.inst_net from daily_flow f join stocks s on s.code=f.code and s.security_type='STOCK' where f.trade_date >= '2025-09-01'")
    _, pg = fetch_rows(cur, "lab_prog", "select p.trade_date, p.code from daily_program p join stocks s on s.code=p.code and s.security_type='STOCK' where p.trade_date >= '2025-09-01' and p.pgtr_net_amt > 0")
    s = Panel(px, fl, {a: b for a, b, _ in R}, {a: c for a, _, c in R}, pg)
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))); lim = now.date() if now.hour * 60 + now.minute >= 1210 else now.date() - dt.timedelta(days=1); final = max(d for d in s.days if d <= lim)
    cols = "v d code name sector sec_rk cap_eok px status xd xpx pct mkt mfe why src".split()
    cur.execute(f"select {','.join(cols)} from lab_trades"); old = {}
    for r in cur.fetchall():
        x = dict(zip(cols, r)); x.update({k: float(x[k]) for k in ("px", "xpx", "pct", "mkt", "mfe") if x[k] is not None}); old[(x["v"], x["d"], x["code"])] = x
    cur.execute("select payload->'last', payload->'ver' from lab_board where id=1"); q = cur.fetchone(); first = {k: dt.date.fromisoformat(v) for k, v in ((q and q[0]) or {}).items()}
    pv = (q and q[1]) or {}; redo = [v for v in RULES if v in first and pv.get(v, 1) != VER.get(v, 1)]; old = {k: r for k, r in old.items() if k[0] not in redo}
    chg, allr = s.ledger(old, final, first, redo)
    cur.execute("""select t.sid, coalesce(st.name, (select j.strategy_name from auto_journal j where j.strategy_id=t.sid and j.strategy_name is not null order by j.trade_date desc limit 1), t.sid), t.code,
        (t.open_ts at time zone 'Asia/Seoul')::date, (t.close_ts at time zone 'Asia/Seoul')::date, t.buy_amt/nullif(t.qty,0), t.pct - coalesce(t.fee,0)/nullif(t.buy_amt,0)*100, t.mfe
        from auto_trips t left join auto_strategies st on st.id=t.sid where t.kind='paper' and t.status='closed' and t.sid is not null and t.sid !~ '^(inverse|sidecar)' and t.pct is not null""")
    trips = [dict(sid=a, name=b, code=c, d=d, xd=e, px=float(p), pct=float(r), mfe=None if m is None else float(m)) for a, b, c, d, e, p, r, m in cur.fetchall()]
    nm = {x["sid"]: x["name"] for x in trips}; cur.execute("select distinct on (strategy_id) strategy_id, strategy_name from auto_journal where strategy_name is not null order by strategy_id, trade_date desc"); nm.update(dict(cur.fetchall()))
    cur.execute("select f.code, coalesce(f.sid, substring(o.origin from '^auto:(.+)$')) from paper_fills f left join paper_orders o on o.id=f.order_id where f.side='buy' and (f.ts at time zone 'Asia/Seoul')::date=%s", (s.days[-1],)); bought = {}
    for c, sid in cur.fetchall(): bought.setdefault(c, []); n = nm.get(sid, sid or "직접 매매"); n in bought[c] or bought[c].append(n)
    pl = board(s, allr, trips, bought, final); pl["last"] = {v: str(max(final, first.get(v, final))) for v in RULES}; pl["ver"] = {v: VER.get(v, 1) for v in RULES}
    js = json.dumps(pl, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    line = [f"검증실 {s.days[-1]} · 확정 {final} · 새로 쓰거나 고친 거래 {len(chg)} · 전체 {len(allr)} · {len(js)//1024}KB"]
    for p in pl["pairs"]: line += [f"{p['name']}: " + " | ".join(f"{k} {z['n']}건 {z.get('avg')}% (시장대비 {z.get('ex')})" for k in ("a", "b") for z in (p[k]["p1"], p[k]["p2"], p[k]["live"])) + " · " + p["vtext"]]
    line += ["오늘 후보: " + ", ".join(x["name"] + ("(매수)" if x["by"] else "") for x in pl["today"])] + [f"{c['name']} {c['n']}건 {c['avg']}% 주도업종 {c['lead']}% 10일선 {c['alt']}% → {c['why']}" for c in pl["cause"]]
    print("\n".join(line)); open("lab_report.md", "w", encoding="utf-8").write("```\n" + "\n".join(line) + "\n```\n")
    if "--dry" in sys.argv: return
    if redo: cur.execute("delete from lab_trades where v = any(%s)", (redo,))
    psycopg2.extras.execute_values(cur, f"insert into lab_trades({','.join(cols)}) values %s on conflict (v,d,code) do update set status=excluded.status, xd=excluded.xd, xpx=excluded.xpx, pct=excluded.pct, mkt=excluded.mkt, mfe=excluded.mfe, why=excluded.why, updated_at=now() where lab_trades.status='open'",
                                   [tuple(r[c] for c in cols) for r in chg], page_size=500) if chg else None
    cur.execute("insert into lab_board(id,d,payload,updated_at) values (1,%s,%s,now()) on conflict (id) do update set d=excluded.d, payload=excluded.payload, updated_at=now()", (s.days[-1], js)); con.commit()


if __name__ == "__main__":
    try: main()
    except Exception:
        import traceback
        with open("lab_report.md", "a", encoding="utf-8") as f: f.write("\n**실패 — 저장 안 됨**\n```\n" + traceback.format_exc()[-1500:] + "\n```\n")
        raise
