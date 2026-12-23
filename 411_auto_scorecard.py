# -*- coding: utf-8 -*-
"""자동매매 왕복 거래 기록 갱신 + 전략별 주간 성적표(2026-12-11, 수익 고도화 A 측정 기반 정비).
- 매번: refresh_auto_trips() 로 auto_trips(보유 0→0 = 1행) 갱신 — 410_auto_trips.sql
- --send: 이번 주(월~오늘, KST) 청산된 매매를 장부·전략별로 묶어 텔레그램 성적표 + 누적 표. 같은 주는 한 번만(auto_config 'scorecard')
  건수, 승률, 평균 손익률, 평균 이익/손실, 손익비, 손익 합계, 평균 MFE, 같은 기간 코스피 대비(매매별 손익률 − 보유 기간 코스피 등락률의 평균)
- 손익은 세금·수수료(auto_trips.fee 추정)를 뺀 값. 출력은 auto_scorecard.md 로도 남김
사용: SUPABASE_DB_URL=... python 411_auto_scorecard.py [--send] [--force]"""
import os, sys, json, datetime as dt, psycopg2, requests

SEND, FORCE = "--send" in sys.argv, "--force" in sys.argv
TOK, CHAT = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
cur.execute("select refresh_auto_trips()"); print("왕복 거래 갱신:", cur.fetchone()[0], "행")

today = (dt.datetime.utcnow() + dt.timedelta(hours=9)).date()
mon = today - dt.timedelta(days=today.weekday())
KIND = {"paper": "가상", "dry": "드라이런", "live": "실전"}
Q = """with t as (
  select a.trip_id, a.kind, a.code, a.sid, a.close_ts, a.status, a.mfe, a.kospi_pct, a.realized - coalesce(a.fee,0) realized, a.pct - coalesce(a.fee,0) / nullif(a.buy_amt,0) * 100 pct, coalesce(s.name, (select j.strategy_name from auto_journal j where j.strategy_id = a.sid and j.strategy_name is not null order by j.trade_date desc limit 1), a.sid, '직접 매매') nm from auto_trips a left join auto_strategies s on s.id = a.sid
  where a.status = 'closed' and (a.close_ts at time zone 'Asia/Seoul')::date between %s and %s)
select kind, nm, count(*) n, sum((realized > 0)::int) wins, round(avg(pct), 2) avg_pct,
  round(avg(pct) filter (where realized > 0), 2) avg_win, round(avg(pct) filter (where realized <= 0), 2) avg_loss,
  round(sum(realized)) pnl, round(avg(mfe), 2) mfe, round(avg(pct - kospi_pct), 2) vs_k
from t group by 1, 2 order by 1, 8 desc"""

def rows(a, b):
    cur.execute(Q, (a, b)); return cur.fetchall()
def f(v, sign=True, suf="%"):
    if v is None: return "–"
    v = float(v); return (f"{v:+.2f}" if sign else f"{v:.2f}") + suf
def won(v): v = int(v or 0); return f"{v:+,}원"
def line(r):
    k, nm, n, w, ap, aw, al, pnl, mfe, vk = r
    pay = f"{float(aw) / abs(float(al)):.2f}" if aw is not None and al not in (None, 0) and float(al) != 0 else "–"
    return f"• {nm}: {n}건 승률 {round(100 * w / n)}% · 평균 {f(ap)} (이익 {f(aw)} / 손실 {f(al)}, 손익비 {pay}) · {won(pnl)} · MFE {f(mfe)} · 코스피 대비 {f(vk)}"
def block(R, title):
    out = [title]
    for kind in [k for k in KIND if any(r[0] == k for r in R)]:
        out.append(f"[{KIND[kind]}]")
        out += [line(r) for r in R if r[0] == kind]
    if len(out) == 1: out.append("• 청산된 매매 없음")
    return "\n".join(out)

wk = rows(mon, today)
cum = rows(dt.date(2000, 1, 1), today)
warn = [f"{r[1]}({KIND[r[0]]} {r[2]}건, 평균 {f(r[4])})" for r in cum if r[2] >= 20 and r[4] is not None and float(r[4]) < 0]
msg = (f"📋 전략별 성적표 · {mon:%m/%d}~{today:%m/%d}\n\n" + block(wk, "이번 주 청산") + "\n\n" + block(cum, "누적(기록 시작 이후)")
       + (f"\n\n참고: 20건 이상인데 평균 손익률이 마이너스 — {', '.join(warn)}" if warn else "")
       + "\n\n손익은 세금·수수료를 뺀 값. MFE = 산 뒤 최고 평가이익(기록 있는 매매만).")
try:  # G 규칙 기록용 추적(412_g_shadow.py, 주문 없음)
    cur.execute("select min(trade_date), max(trade_date), (array_agg(eq order by trade_date desc))[1], (array_agg(kospi_eq order by trade_date desc))[1], "
                "(array_agg(inv_eq order by trade_date desc))[1], (array_agg(next_mode order by trade_date desc))[1], count(*) filter (where mode='stock'), count(mode) from g_shadow")
    g = cur.fetchone()
    if g and g[1]:
        msg += (f"\n\n🧪 주도주 종가 진입(G) 기록용 추적 {g[0]:%m/%d}~{g[1]:%m/%d}, 주문 없음\n"
                f"• 누적 {100*(float(g[2])-1):+.2f}% · 코스피 {100*(float(g[3])-1):+.2f}% · 인버스만 {100*(float(g[4])-1):+.2f}%\n"
                f"• {g[7]}거래일 중 주식 {g[6]}일 · 다음 날 {'주식' if g[5]=='stock' else '인버스' if g[5]=='inverse' else '–'}")
except Exception as e:
    print("G 추적 요약 생략:", e)
try:  # 전략 검증실(448_lab.py): 원본과 개선판, 주문 없는 기록
    cur.execute("select payload from lab_board where id = 1"); r = cur.fetchone()
    if r:
        fx = lambda z: f"{z['n']}건 평균 {f(z['avg'])}(시장 대비 {f(z['ex'], suf='%p')})" if z.get("n") else f"끝난 거래 없음(보유 {z.get('hold', 0)})"
        msg += "\n\n🔬 전략 검증실 · 원본과 개선판(주문 없음)\n" + "\n".join(f"• {p['name']}: 원본 {fx(p['a']['live'])} / 개선판 {fx(p['b']['live'])} → {p['vtext']}" for p in r[0]["pairs"])
        if (dt.date.today() - dt.date.fromisoformat(r[0]["d"])).days > 3: msg += f"\n⚠️ 검증실 계산이 {r[0]['d']} 이후 멈춰 있습니다"
        ok = [p["name"] for p in r[0]["pairs"] if p["verdict"] == "ok"]
        if ok: msg += f"\n✅ 교체 기준 충족: {', '.join(ok)} — 승인하시면 가상매매에 반영합니다"
except Exception as e:
    print("검증실 요약 생략:", e)
print(msg)
open("auto_scorecard.md", "w").write("```\n" + msg + "\n```\n")
if not SEND: raise SystemExit
cur.execute("select value from auto_config where key = 'scorecard'")
r = cur.fetchone(); last = (r[0] or {}).get("last") if r else None
if last == str(mon) and not FORCE: print(f"{mon} 주 이미 보냄 — 건너뜀"); raise SystemExit
if not (TOK and CHAT): print("텔레그램 설정 없음 — 출력만"); raise SystemExit
resp = requests.post(f"https://api.telegram.org/bot{TOK}/sendMessage", data={"chat_id": CHAT, "text": msg}, timeout=20)
print("텔레그램:", resp.status_code)
if resp.ok:
    cur.execute("insert into auto_config(key, value, updated_at) values ('scorecard', %s, now()) on conflict (key) do update set value = excluded.value, updated_at = now()",
                (json.dumps({"last": str(mon)}),))
