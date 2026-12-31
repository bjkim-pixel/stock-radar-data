# -*- coding: utf-8 -*-
"""국면 전략 계산 엔진 → sw_daily(시장 상태·모의 성과), sw_picks(모의 바스켓 종목), sw_basket(외국인 매집 순위 — 자동매매 P 전략이 다음 거래일 15:10 에 읽음).
2026-12-23 개편(451_sw_basket.sql):
 · 그날 이미 등록돼 있던 종목만 사용(예전엔 나중에 등록한 종목까지 과거에 산 것으로 계산해 성과가 부풀려짐)
 · 지난 기록은 고정: 마지막 2거래일만 새로 쓰고, 그 앞은 다시 계산하지 않음(ver=2). 처음 한 번만 전체를 만든다
 · ① 선별 매수와 ③ 결합은 그만둠(당시 등록 종목만으로 다시 계산하니 11/10 이후 건당 −1.1%, 같은 날 비슷한 종목 평균보다 못함)
규칙
 ② 반등 매도 인버스(관찰만): 코스피 < 60일선 & 3일 +4%↑ → KODEX 인버스 5거래일
 ④ 외국인 매집 바스켓: 시총 2조↓ · 20일 평균 거래대금 30억↑ 중 외국인 20일 순매수 ÷ 시총 상위 15, 같은 금액 · 5거래일마다 교체(남은 종목은 재조정 없음)
    + 코스피가 60일선 아래면 KODEX 인버스를 바스켓과 같은 금액. 수익률은 최대 투입액(바스켓 + 인버스) 대비, 왕복 비용 0.25%
사용: SUPABASE_DB_URL=... python 147_sw_engine.py"""
import os, math, json
import psycopg2
from psycopg2.extras import execute_values, Json
src = open("145_sw_absret_bt.py", encoding="utf-8").read()
exec(src.split('P("# 절대수익 전략 백테스트')[0])          # 데이터 적재 + run/hold (조회 전용 연결)
START = pd.Timestamp("2026-08-03"); LIVE = pd.Timestamp("2026-11-10"); VER = 2
N, EVERY, CHG_MAX, COST = 15, 5, 28.0, 0.0025
wconn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); wconn.autocommit = False; wc = wconn.cursor()
from px_cache import fetch_static
_, _meta_rows = fetch_static(wc, "sw_meta", "select s.code, s.first_seen, s.nxt_ok, s.name, v.sector from stocks s left join v_stock_sector v on v.code=s.code where s.security_type='STOCK'")
META = {r[0]: r[1:] for r in _meta_rows}

def reg_mask(index, codes, first_seen):
    """그날 이미 등록돼 있던 종목만 True (first_seen 이 비어 있으면 처음부터 있던 종목)"""
    return pd.DataFrame({c: (index >= pd.Timestamp(first_seen[c])) if first_seen.get(c) else True for c in codes}, index=index)

def basket_sim(D, R, CHG, score, elig, down, inv, start_i, n=N, every=EVERY, cost=COST):
    """주문 방식 그대로의 모의: i일 종가에 (i−1일까지의 순위로) 교체, 종목당 1칸. 반환 (일별 손익 ÷ 최대 투입 2n칸, 일별 보유 종목, 인버스 보유 여부)"""
    pos, h, out, held, hd = {}, 0.0, [], [], []
    for i in range(len(D)):
        pnl = 0.0
        if i < start_i: out.append(0.0); held.append([]); hd.append(False); continue
        for c in pos:
            g = R.iat[i, R.columns.get_loc(c)]; g = 0.0 if g != g else g
            pnl += pos[c] * g; pos[c] *= 1 + g
        if h:
            g = inv.iloc[i]; g = 0.0 if g != g else g; pnl += h * g; h *= 1 + g
        if (i - start_i) % every == 0:
            s = score.iloc[i - 1].where(elig.iloc[i - 1]).dropna().sort_values(ascending=False)
            hot = CHG.iloc[i].reindex(s.index) >= CHG_MAX
            top = list(s[~(hot & ~s.index.isin(list(pos)))].index[:n])
            for c in [c for c in pos if c not in top]: pnl -= pos.pop(c) * cost / 2
            for c in top:
                if c not in pos: pos[c] = 1.0; pnl -= cost / 2
        on = bool(down.iloc[i]) and bool(pos)
        if on and not h: h = float(n); pnl -= h * CE
        elif h and not on: pnl -= h * CE; h = 0.0
        out.append(pnl / (2 * n)); held.append(list(pos)); hd.append(h > 0)
    return pd.Series(out, index=D), held, hd

REG = reg_mask(D, list(C.columns), {c: m[0] for c, m in META.items()})
SM = LIQ & C.notna() & (CAP <= 2e12) & REG
fo_now = FO.rolling(20, min_periods=15).sum() / CAP        # 그날까지(순위는 다음 거래일에 씀)
down = (KS < ma[60]); ret3 = KS / KS.shift(3) - 1
sig = (ret3 >= 0.04) & down
winv = hold(sig, 5)
r2, _ = run(wv=winv)
i0 = int((D >= START).argmax())
r4, held, hdg = basket_sim(D, R, CHG, fo_now, SM, down, INV, i0)
idx = D[i0:]
last_sig = pd.Series(np.where(sig.fillna(False), np.arange(len(D)), np.nan), index=D).ffill()
left = (5 - (pd.Series(np.arange(len(D)), index=D) - last_sig)).where(winv > 0, 0).fillna(0).astype(int)
f = lambda v, n=4: None if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))) else round(float(v), n)

# ── 성과: 지난 기록은 그대로 두고 마지막 2거래일만 새로 씀 ──
wc.execute("select trade_date, eq2, eq4, eqk from sw_daily where ver=%s order by trade_date", (VER,))
old = {pd.Timestamp(a): (float(b), float(c), float(e)) for a, b, c, e in wc.fetchall()}
keep_before = idx[-2] if len(idx) > 1 else idx[-1]
kept = [d for d in idx if d in old and d < keep_before]
full = not kept
base = (100.0, 100.0, 100.0) if full else old[kept[-1]]
todo = idx if full else [d for d in idx if d > kept[-1]]
pos = {d: i for i, d in enumerate(D)}
rows = []; e2, e4, ek = base
for d in todo:
    a, b, k = [0.0 if x != x else float(x) for x in (r2[d], r4[d], kr[d])]
    if full and d == idx[0]: a = b = k = 0.0
    e2 *= 1 + a; e4 *= 1 + b; ek *= 1 + k
    rows.append((d.date(), f(KS[d], 2), f(ma[60][d], 2), f(hi20[d], 2), f(lo20[d], 2), f(pos20[d]), f(ret3[d] * 100, 2), bool(down[d]), bool(sig[d]), bool(winv[d] > 0), int(left[d]),
                 f(a * 100), f(b * 100), f(k * 100), f(e2, 3), f(e4, 3), f(ek, 3), bool(d >= LIVE), len(held[pos[d]]), VER))
vol20 = R.abs().rolling(20, min_periods=10).mean() * 100
picks = []
for d in (todo[-60:] if full else todo):
    for c in held[pos[d]]:
        cap = CAP.at[d, c]
        picks.append((d.date(), c, "basket", f(C.at[d, c], 2), f(CHG.at[d, c], 2), f(AMT.at[d, c] / 1e8, 1), f(cap / 1e8, 0), f(fo_now.at[d, c] * 100, 3), f(100 / N, 2), f(vol20.at[d, c], 2), (META.get(c) or (0, None))[1]))
if full: wc.execute("delete from sw_daily"); wc.execute("delete from sw_picks")
else:
    wc.execute("delete from sw_daily where trade_date>=%s", (todo[0].date(),)); wc.execute("delete from sw_picks where trade_date>=%s", (todo[0].date(),))
execute_values(wc, "insert into sw_daily(trade_date,kospi,ma60,box_hi,box_lo,pos20,ret3,trend_down,inv_signal,inv_hold,inv_left,r2,r4,rk,eq2,eq4,eqk,is_live,n_basket,ver) values %s", rows, page_size=500)
if picks: execute_values(wc, "insert into sw_picks(trade_date,code,kind,close,chg,amt_eok,cap_eok,fo20_pct,weight,vol20,nxt_ok) values %s", picks, page_size=1000)

# ── 외국인 매집 순위(자동매매 P 전략용): 오늘 수급이 다 들어온 날만 저장 ──
d = D[-1]; el = SM.loc[d]; flow_ok = float((FO.loc[d][el[el].index] != 0).mean()) if el.any() else 0.0
s = fo_now.loc[d].where(el).dropna().sort_values(ascending=False)
if flow_ok >= 0.8 and len(s) >= 40:
    lst = [dict(c=c, n=META[c][2], s=META[c][3] or "", fo=round(float(v) * 100, 3), cap=round(float(CAP.at[d, c]) / 1e8), a20=round(float(A20.at[d, c]) / 1e8, 1), px=f(C.at[d, c], 0), chg=f(CHG.at[d, c], 2)) for c, v in s.head(40).items()]
    wc.execute("insert into sw_basket(d,payload) values(%s,%s) on conflict(d) do update set payload=excluded.payload, updated_at=now()", (d.date(), Json(dict(list=lst, pool=int(len(s)), flow=round(flow_ok, 2)))))
    wc.execute("delete from sw_basket where d < %s", ((d - pd.Timedelta(days=60)).date(),))
# ── 짝꿍매매 "아직 안 오른 짝꿍"(2026-12-23): 같은 업종에서 최근 60거래일 등락률 상관이 가장 높은 종목(0.4 이상) ──
RW = R.iloc[-60:]; use = [c for c in C.columns if bool(LIQ.at[d, c]) and RW[c].notna().sum() >= 40 and META.get(c) and META[c][3]]
secs = {}
for c in use: secs.setdefault(META[c][3], []).append(c)
pmap = {c: ["", 0] for c in use}
for g in secs.values():
    if len(g) < 2: continue
    cr = RW[g].corr(min_periods=40); m = cr.to_numpy(copy=True); np.fill_diagonal(m, np.nan)
    for i, c in enumerate(g):
        if np.isnan(m[i]).all(): continue
        j = int(np.nanargmax(m[i]))
        if m[i][j] >= 0.4: pmap[c] = [g[j], round(float(m[i][j]), 2)]
wc.execute("delete from pair_map where d<>%s", (d.date(),))
wc.execute("insert into pair_map(d,payload) values(%s,%s) on conflict(d) do update set payload=excluded.payload, updated_at=now()", (d.date(), Json(dict(map=pmap))))
wconn.commit()
L = ["# 국면 전략 엔진", f"- 기준일 {d:%Y-%m-%d} · sw_daily {'전체 새로' if full else '마지막'} {len(rows)}행 · 고정된 지난 기록 {len(kept)}행",
     f"- 코스피 {KS[d]:,.2f} · 60일선 {ma[60][d]:,.2f} ({'아래' if down[d] else '위'}) · 3일 {ret3[d]*100:+.1f}%",
     f"- ② 신호 {'발생' if sig[d] else '없음'} · 보유 {'중(' + str(int(left[d])) + '일 남음)' if winv[d] > 0 else '없음'} ‖ ④ 모의 보유 {len(held[-1])}종목 · 인버스 {'보유' if hdg[-1] else '없음'}",
     f"- 누적(2026-08-03=100): ② {e2:.1f} · ④ {e4:.1f} · 코스피 {ek:.1f}",
     f"- 외국인 매집 순위: 수급 채움 {flow_ok*100:.0f}% · 대상 {len(s)}종목 · " + ("저장" if flow_ok >= 0.8 and len(s) >= 40 else "저장 안 함(오늘 수급이 아직 없음)"),
     "- 상위 15: " + ", ".join(META[c][2] for c in s.index[:15])]
open("sw_engine_report.md", "w", encoding="utf-8").write("\n".join(L) + "\n"); print("\n".join(L))
