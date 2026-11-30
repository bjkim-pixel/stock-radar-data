# -*- coding: utf-8 -*-
"""시장경보 단계 상승 예상(순수 함수). 거래소 원문 검증 전 — 참고 자료(2025-12 기준) 수치 사용.
- 투자경고 예고/지정(투자주의 단계): 3일 +100% · 5일 +60% · 15일 +100%, 그리고 당일 종가가 최근 15일 종가 중 최고가
- 투자위험(투자경고 단계): 3일 +45% · 5일 +60% · 15일 +100%, 최근 15일 최고가
- 지수 대비 상승률(경고·위험 5배/3배)·불건전 매매 요건(계좌 관여)은 외부에서 알 수 없어 반영하지 않음.
"""
import datetime as dt, re, os
RULES = {"01": ("투자경고", [(3, 100, "3일 +100%"), (5, 60, "5일 +60%"), (15, 100, "15일 +100%")]),
         "02": ("투자위험", [(3, 45, "3일 +45%"), (5, 60, "5일 +60%"), (15, 100, "15일 +100%")])}
def tick(p):
    for lim, t in ((2000, 1), (5000, 5), (20000, 10), (50000, 50), (200000, 100), (500000, 500)):
        if p < lim: return t
    return 1000
def ceil_tick(p):
    t = tick(p); return int(-(-p // t) * t)
def load_holidays(path):
    try:
        s = open(path, encoding="utf-8").read()
    except OSError:
        return set()
    return set(re.findall(r"\d{4}-\d{2}-\d{2}", re.sub(r"#.*", "", s)))
def next_days(last, n, holidays):
    out, d = [], last
    while len(out) < n:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in holidays: out.append(d)
    return out
def up_forecast(closes, last_date, level, holidays=frozenset(), horizon=5):
    """closes: 오래된→최신 종가 목록(마지막 = 오늘). level '01'|'02'. 반환 dict 또는 None."""
    if level not in RULES or len(closes) < 6: return None
    nxt, rules = RULES[level]; cur = closes[-1]; days = next_days(last_date, horizon, holidays); rows = []
    for k in range(1, horizon + 1):
        cands = []
        for n, pct, lbl in rules:
            j = len(closes) - 1 + k - n          # day(k-n)의 위치 (k-n<=0 이면 이미 아는 종가)
            if k - n <= 0 and j >= 0: cands.append((closes[j] * (1 + pct / 100), lbl))
        if not cands: continue
        need, lbl = min(cands)
        win = [closes[len(closes) - 1 + d] for d in range(k - 14, 1) if 0 <= len(closes) - 1 + d < len(closes) and d <= 0]
        hi15 = max(win) if win else 0
        if hi15 > need: need, lbl = hi15 + 1, lbl + " · 15일 최고가 경신"
        need = ceil_tick(need)
        rows.append({"k": k, "date": days[k - 1].isoformat(), "need": need, "pct": round((need / cur - 1) * 100, 1), "rule": lbl})
    return {"to": nxt, "rows": rows}
def halt_forecast(closes, dates, level, since, since_known):
    """투자경고 중 거래정지(지정 후 2거래일 +40%이고 지정 전일·전일 종가 상회) / 투자위험 3연속 상승 정지 — 지정일을 알 때만."""
    if level not in ("02", "03") or not since_known or not since: return None
    ds = [d.isoformat() if hasattr(d, "isoformat") else str(d) for d in dates]
    if since.isoformat() not in ds: return None
    i0 = ds.index(since.isoformat())
    if i0 < 1: return None
    base = closes[i0 - 1]    # 지정일 전일 종가
    after = closes[i0:]      # 지정일 포함
    if level == "02":
        return {"kind": "투자경고 → 매매거래정지(1일)", "base": base,
                "text": f"지정 이후 2거래일 상승률 40% 이상이고 종가가 지정 전일({base:,.0f}원)·전일 종가를 넘으면 다음 거래일 1일 정지",
                "need_next": ceil_tick(max(closes[-2] * 1.40, base, closes[-1]) + 1) if len(closes) >= 3 else None}
    run = 0
    for j in range(i0 + 1, len(closes)):
        if closes[j] > base and closes[j] > closes[j - 1]: run += 1
        else: run = 0
    return {"kind": "투자위험 → 매매거래정지(1일)", "base": base, "run": run,
            "text": f"지정 후 3거래일 연속 종가가 지정 전일({base:,.0f}원)·전 거래일보다 높으면 다음 거래일 1일 정지(현재 {run}/3일 연속)",
            "need_next": ceil_tick(max(base, closes[-1]) + 1)}
def heat_ratios(rows):
    """rows: 오래된→최신 [(close,high,low,volume)] ≥ 43일. 단기과열 근접도(가격 130% · 2일 거래 500% · 2일 변동성 150%)."""
    if len(rows) < 43: return None
    prev = rows[-42:-2]; last2 = rows[-2:]
    avgc = sum(r[0] for r in prev) / len(prev)
    if avgc <= 0: return None
    vol = lambda rs: sum(r[3] or 0 for r in rs) / len(rs)
    rng = lambda rs: sum(((r[1] - r[2]) / r[2] * 100 if r[2] else 0) for r in rs) / len(rs)
    pv, vv = vol(prev), rng(prev)
    return {"price": round(rows[-1][0] / avgc * 100, 1), "volume": round(vol(last2) / pv * 100, 1) if pv else None,
            "volat": round(rng(last2) / vv * 100, 1) if vv else None}
