#!/usr/bin/env python3
"""426_seasons_calc.py — 시장 사계·달걀 주간 판정 (2단계). 2026-12-15 bj: 2020년부터 계산.

판정(기획안 'STOCK RADAR 시장 사계·달걀 탭 기획안'):
- 주가 강함: 그 주 코스피 종가 > 최근 20주 평균(그 주 포함).
- 이익 강함: 수출 전년 대비 증가율 3개월 평균 > +2%, 또는 3개월 전 같은 값보다 +5%p 넘게 좋아짐.
  그 주에 이미 나온 달만 씀(수출 M월 값은 M+1월 1일부터 쓴 것으로 봄. 실제 저장 자료는 이보다 늦게 들어옴).
- 국면: 강+강 실적, 강+약 금융, 약+강 역금융, 약+약 역실적. 같은 결과가 2주 연속 나와야 확정.
- 확신도: 국면이 기대하는 금리 방향(금융·역실적=하락, 실적·역금융=상승)과
  국고채 10년물 26주 변화(±0.1%p 넘을 때), 기준금리 26주 변화가 몇 개 맞는지(2 높음, 1 보통, 0 낮음).
- 금리 달걀(A~F): 마지막 기준금리 변경이 52주 안이면 오르는 중(E: 바닥+0.5%p 이하, F: 그 위)
  또는 내리는 중(B: 고점-0.5%p 이상, C: 그 아래). 52주 넘게 그대로면 마지막이 인상 A(정점), 인하 D(바닥).
  10년물 13주 변화가 기준금리 방향과 반대로 0.25%p 넘으면 '다음 칸으로 가는 중'.
- 원조 달걀(A1~B3): 코스피+코스닥 거래대금 4주 평균의 최근 52주 범위 안 위치(pos)와 13주 평균 대비 방향.
  주가 강: pos<0.33 A1, pos>=0.8 A3, 그 사이 A2.
  주가 약: 52주 고점 대비 -20% 이상 빠졌고 pos>=0.7 이면 B3(투매), 거래가 줄고 pos>=0.35 면 B1, 나머지 B2.
  신용융자는 아직 자료가 없어 쓰지 않음.
실행: python 426_seasons_calc.py [--dry] [--from 2020-01-06]
"""
import os, sys, json, datetime, statistics

FROM = datetime.date(2020, 1, 6)
for i, a in enumerate(sys.argv):
    if a == "--from": FROM = datetime.date.fromisoformat(sys.argv[i + 1])
DRY = "--dry" in sys.argv
PH_ORDER = ["금융", "실적", "역금융", "역실적"]
EXPECT = {"금융": -1, "역실적": -1, "실적": 1, "역금융": 1}


def sign(x, eps=0.0):
    return 0 if x is None or abs(x) <= eps else (1 if x > 0 else -1)


def month_add(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return datetime.date(y, m + 1, 1)


def base_on(base_rows, d):
    v = None
    for e, r in base_rows:
        if e <= d: v = r
        else: break
    return v


def compute(kospi, rate_wk, base_rows, exports, money):
    """kospi {월요일: 종가}, rate_wk {월요일: 10년물}, base_rows [(시행일, 금리)] 오름차순,
    exports {월초: 수출}, money {날짜: 코스피+코스닥 거래대금(억원)} → 주별 판정 목록."""
    weeks = sorted(kospi)
    closes = [kospi[w] for w in weeks]
    # 거래대금 주평균(장이 열린 날만)
    wk_amt = {}
    for d, a in money.items():
        if a: wk_amt.setdefault(d - datetime.timedelta(days=d.weekday()), []).append(a)
    wk_amt = {w: sum(v) / len(v) for w, v in wk_amt.items()}

    def yoy(m):
        p = month_add(m, -12)
        return exports[m] / exports[p] - 1 if m in exports and p in exports else None

    def e3(m_last):  # m_last 까지 3개월 평균 전년비
        v = [yoy(month_add(m_last, -k)) for k in range(3)]
        v = [x for x in v if x is not None]
        return sum(v) / len(v) if v else None

    out, cur, pend = [], None, None
    for i, w in enumerate(weeks):
        if w < FROM or i < 19: continue
        fri = w + datetime.timedelta(days=4)
        c = closes[i]; ma20 = sum(closes[i - 19:i + 1]) / 20
        bull = c > ma20
        m_last = month_add(datetime.date(fri.year, fri.month, 1), -1)   # 그 주에 나와 있는 마지막 달
        while m_last not in exports and m_last > datetime.date(2004, 1, 1): m_last = month_add(m_last, -1)
        e_now, e_prev = e3(m_last), e3(month_add(m_last, -3))
        strong = e_now is not None and (e_now > 0.02 or (e_prev is not None and e_now - e_prev > 0.05))
        raw = ("실적" if strong else "금융") if bull else ("역금융" if strong else "역실적")
        # 2주 연속 확정
        if cur is None: cur = raw
        elif raw != cur:
            if pend == raw: cur, pend = raw, None
            else: pend = raw
        else: pend = None
        # 금리
        w26, w13 = w - datetime.timedelta(weeks=26), w - datetime.timedelta(weeks=13)
        r_now, r26, r13 = rate_wk.get(w), rate_wk.get(w26), rate_wk.get(w13)
        if r_now is None:   # 이번 주 값이 아직 없으면 직전 주
            r_now = rate_wk.get(w - datetime.timedelta(weeks=1))
        d10 = None if r_now is None or r26 is None else r_now - r26
        d10_13 = None if r_now is None or r13 is None else r_now - r13
        b_now, b26 = base_on(base_rows, fri), base_on(base_rows, fri - datetime.timedelta(weeks=26))
        db = None if b_now is None or b26 is None else b_now - b26
        agree = sum(1 for s in (sign(d10, 0.1), sign(db)) if s != 0 and s == EXPECT[cur])
        conf = ["낮음", "보통", "높음"][agree]
        # 금리 달걀
        chg = [(e, r, r - p) for (e, r), (_, p) in zip(base_rows[1:], base_rows[:-1]) if e <= fri and r != p]
        egg_r, moving = None, False
        if chg:
            last_e, last_r, last_d = chg[-1]
            # 같은 방향으로 이어진 변경의 출발점(바닥/고점)
            j = len(chg) - 1
            while j > 0 and sign(chg[j - 1][2]) == sign(last_d): j -= 1
            start = chg[j][1] - chg[j][2]
            if (fri - last_e).days <= 364:
                if last_d > 0: egg_r = "E" if b_now <= start + 0.5 else "F"
                else: egg_r = "B" if b_now >= start - 0.5 else "C"
                moving = d10_13 is not None and sign(d10_13, 0.25) == -sign(last_d)
            else:
                egg_r = "A" if last_d > 0 else "D"
                moving = d10_13 is not None and sign(d10_13, 0.25) == -sign(last_d)
        # 원조 달걀
        aw = [x for x in sorted(wk_amt) if x <= w]
        egg_o, pos, dd = None, None, None
        if len(aw) >= 56:
            a4 = [sum(wk_amt[x] for x in aw[k - 3:k + 1]) / 4 for k in range(len(aw) - 52, len(aw))]
            lo, hi = min(a4), max(a4)
            pos = (a4[-1] - lo) / (hi - lo) if hi > lo else 0.5
            a13 = sum(wk_amt[x] for x in aw[-13:]) / 13
            hi52 = max(closes[max(0, i - 51):i + 1]); dd = c / hi52 - 1
            if bull: egg_o = "A1" if pos < 0.33 else ("A3" if pos >= 0.8 else "A2")
            elif dd <= -0.2 and pos >= 0.7: egg_o = "B3"
            elif a4[-1] < a13 and pos >= 0.35: egg_o = "B1"
            else: egg_o = "B2"
        out.append({"week": w, "phase": cur, "raw": raw, "confirmed": pend is None, "confidence": conf,
                    "egg_rate": egg_r, "egg_rate_moving": moving, "egg_orig": egg_o,
                    "inputs": {"kospi": round(c, 2), "ma20": round(ma20, 2), "exp_month": m_last.isoformat()[:7],
                               "exp_yoy3": None if e_now is None else round(e_now * 100, 1),
                               "exp_yoy3_prev": None if e_prev is None else round(e_prev * 100, 1),
                               "kr10": r_now, "kr10_26w": None if d10 is None else round(d10, 2),
                               "base": b_now, "base_26w": db,
                               "amt_pos52": None if pos is None else round(pos, 2),
                               "dd52": None if dd is None else round(dd * 100, 1)}})
    return out


EXT = [("2020-01", "2020-02", "역실적"), ("2020-03", "2020-06", "금융"), ("2020-07", "2021-06", "실적"),
       ("2021-07", "2022-06", "역금융"), ("2022-07", "2022-12", "역실적"), ("2023-01", "2023-06", "금융"),
       ("2023-07", "2024-07", "실적"), ("2024-08", "2024-12", "역실적"), ("2025-01", "2025-06", "금융"),
       ("2025-07", "2026-06", "실적"), ("2026-07", "2026-12", "역금융")]


def ext_phase(ym):
    for a, b, s in EXT:
        if a <= ym <= b: return s
    return None


def monthly(out, key="phase"):
    """달마다 마지막 주 판정(월말 기준)."""
    m = {}
    for r in out: m[r["week"].isoformat()[:7]] = r[key]
    return m


def main():
    import psycopg2
    from psycopg2.extras import execute_values
    con = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); cu = con.cursor()
    start = FROM - datetime.timedelta(weeks=60)
    cu.execute("""select date_trunc('week', trade_date)::date, (array_agg(idx_close order by trade_date desc))[1]
                  from market_cap_daily where market='KOSPI' and idx_close is not null and trade_date >= %s group by 1""", (start,))
    kospi = {w: float(c) for w, c in cu.fetchall()}
    cu.execute("select week, kr10 from season_rate_weekly where kr10 is not null"); rate_wk = {w: float(v) for w, v in cu.fetchall()}
    cu.execute("select eff_date, rate from season_base_rate order by 1"); base_rows = [(d, float(r)) for d, r in cu.fetchall()]
    cu.execute("select month, value from season_macro_monthly where item='EXP'"); exports = {m: float(v) for m, v in cu.fetchall()}
    cu.execute("select d, coalesce(kospi_amt,0)+coalesce(kosdaq_amt,0) from season_money_daily where coalesce(kospi_amt,0) > 0")
    money = {d: float(a) for d, a in cu.fetchall()}
    out = compute(kospi, rate_wk, base_rows, exports, money)
    report(out)
    if DRY:
        print("\n시험 실행이라 DB에는 쓰지 않았습니다."); return
    conf_num = {"낮음": 0.0, "보통": 0.5, "높음": 1.0}   # season_log.confidence 는 0~1 숫자
    rows = [(r["week"], r["phase"], r["confirmed"], conf_num[r["confidence"]], r["egg_orig"],
             r["egg_rate"] + ("→" if r["egg_rate_moving"] else "") if r["egg_rate"] else None,
             json.dumps({**r["inputs"], "raw": r["raw"], "confidence_label": r["confidence"]}, ensure_ascii=False), None) for r in out]
    execute_values(cu, """insert into season_log(week, phase, confirmed, confidence, egg_orig, egg_rate, inputs, checklist) values %s
        on conflict(week) do update set phase=excluded.phase, confirmed=excluded.confirmed, confidence=excluded.confidence,
        egg_orig=excluded.egg_orig, egg_rate=excluded.egg_rate, inputs=excluded.inputs, updated_at=now()""", rows)
    con.commit(); print(f"\nseason_log {len(rows)}행 저장")


def report(out):
    mm, mr = monthly(out), monthly(out, "raw")
    ok = sum(1 for ym, p in mm.items() if ext_phase(ym) == p)
    okr = sum(1 for ym, p in mr.items() if ext_phase(ym) == p)
    n = sum(1 for ym in mm if ext_phase(ym))
    print(f"# 시장 사계 주간 판정 {out[0]['week']}~{out[-1]['week']} ({len(out)}주)")
    print(f"- 외부 표와 같은 달(월말 주 기준): 확정 {ok}/{n}, 2주 확정 없이 {okr}/{n}")
    seg = []
    for r in out:
        if seg and seg[-1][2] == r["phase"]: seg[-1][1] = r["week"]
        else: seg.append([r["week"], r["week"], r["phase"]])
    print("- 국면 구간:")
    for a, b, s in seg: print(f"  {a} ~ {b} {s}")
    last = out[-1]
    print(f"- 최근 주 {last['week']}: {last['phase']}({'확정' if last['confirmed'] else '전환 신호'}), 확신도 {last['confidence']}, "
          f"금리 달걀 {last['egg_rate']}{' (다음 칸으로 가는 중)' if last['egg_rate_moving'] else ''}, 원조 달걀 {last['egg_orig']}")
    print(f"  근거: {json.dumps(last['inputs'], ensure_ascii=False)}")


if __name__ == "__main__":
    main()
