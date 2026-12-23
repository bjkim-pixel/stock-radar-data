# -*- coding: utf-8 -*-
"""국면 전략 알림(ntfy). 환경변수 NTFY_TOPIC 이 없으면 아무것도 보내지 않는다.
보내는 경우: 반등 매도 인버스 신규 신호 · 데이터 점검 경고(153이 만든 sw_check_report.md). (① 선별 매수 알림은 2026-12-23 그만둠 · 바스켓 매매는 자동매매 P 전략이 텔레그램으로 알림)
같은 날 같은 종류는 sw_alert_log 로 한 번만 보낸다."""
import os, sys, json, requests, psycopg2
import datetime as _dt
_kst = _dt.datetime.utcnow() + _dt.timedelta(hours=9)
if _kst.hour * 60 + _kst.minute < 15 * 60 + 45:      # 장중 계산분은 종가 전 잠정치 — 신호가 바뀔 수 있어 알리지 않는다
    print("장중(15:45 이전) 계산분 — 알림 건너뜀"); sys.exit(0)
topic = os.environ.get("NTFY_TOPIC", "").strip()
conn = psycopg2.connect(os.environ["SUPABASE_DB_URL"]); conn.autocommit = True; cur = conn.cursor()
cur.execute("create table if not exists public.sw_alert_log(key text primary key, sent_at timestamptz not null default now())")
cur.execute("alter table public.sw_alert_log enable row level security")
def send(key, title, msg, prio=3):
    cur.execute("select 1 from sw_alert_log where key=%s", (key,))
    if cur.fetchone(): return print("이미 보냄:", key)
    if not topic: return print("NTFY_TOPIC 없음 — 보내지 않음:", title, msg)
    r = requests.post("https://ntfy.sh/", data=json.dumps({"topic": topic, "title": title, "message": msg, "priority": prio, "tags": ["chart_with_upwards_trend"]}), timeout=20)
    print(key, r.status_code)
    if r.ok: cur.execute("insert into sw_alert_log(key) values(%s) on conflict do nothing", (key,))
cur.execute("select trade_date,inv_signal from sw_daily order by trade_date desc limit 1")
t = cur.fetchone()
if t and t[1]:
    send(f"{t[0]}:inv", "반등 매도 인버스 신호(관찰용)", f"{t[0]} 코스피가 60일선 아래에서 3일간 4% 이상 반등했습니다. 사례가 적어 참고만 하세요.", 3)
if os.path.exists("sw_check_report.md"):
    txt = open("sw_check_report.md", encoding="utf-8").read()
    if "⚠" in txt:
        import datetime as dt
        send(f"{dt.date.today()}:check:{hash(txt)%100000}", "데이터 점검 경고", "\n".join(l for l in txt.splitlines() if "⚠" in l)[:900], 4)
