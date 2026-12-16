#!/usr/bin/env python3
"""늦게 온 깃허브 예약 실행 막기 (2026-12-17 bj 승인, 1단계).

깃허브 예약(schedule)은 이 저장소에서 보통 10~18시간 늦게 시작한다(12월 실측: 2시간 안에 시작 0건).
정시 실행은 Render 서버(gh-cron.js)·통합 실행기(run_pipeline)·Supabase(pg_cron)가 workflow_dispatch로 맡고,
깃허브 예약은 그것들이 모두 실패했을 때의 보조로만 남긴다. 이 스크립트는 예약 실행이 '쓸모없이 늦게' 왔을 때 건너뛰게 한다.

판정(예약 실행일 때만, 수동·호출 실행은 항상 진행):
  1) 예약 시각에서 max_late 분 안이면 진행
  2) 평일 08:00~15:40 KST(장중)면 건너뜀
  3) 예약 시각과 오늘 날짜(KST)가 다르면 건너뜀
  4) 예약 시각 무렵(5분 전부터) 같은 워크플로가 수동/정시 실행으로 이미 돌았으면 건너뜀
     also_workflow 가 있으면 그 워크플로(통합 실행기)가 also_title 로 also_lookback 분 전부터 돌았는지도 봄
  5) 위에 해당 없으면 진행(정시 실행이 빠졌으니 늦게라도 한 번)
출력: go=true|false, reason
"""
import datetime as dt, json, os, sys, urllib.request

KST = dt.timezone(dt.timedelta(hours=9))


def field(s, lo, hi):
    out = set()
    for part in s.split(','):
        step = 1
        if '/' in part:
            part, st = part.split('/'); step = int(st)
        if part == '*':
            a, b = lo, hi
        elif '-' in part:
            a, b = map(int, part.split('-'))
        else:
            a = b = int(part)
        out.update(range(a, b + 1, step))
    return out


def last_slot(cron, now):
    """cron(UTC) 기준 now 이전(같거나) 가장 최근 예약 시각."""
    m, h, dom, mon, dow = cron.split()
    M, H, D, MO = field(m, 0, 59), field(h, 0, 23), field(dom, 1, 31), field(mon, 1, 12)
    W = {0 if x == 7 else x for x in field(dow, 0, 7)}
    t = now.replace(second=0, microsecond=0)
    for _ in range(60 * 24 * 40):
        cw = (t.weekday() + 1) % 7
        domok, dowok = t.day in D, cw in W
        ok = (domok or dowok) if (dom != '*' and dow != '*') else (domok and dowok)
        if ok and t.month in MO and t.hour in H and t.minute in M:
            return t
        t -= dt.timedelta(minutes=1)
    return None


def runs_since(repo, wf, since, token):
    url = (f"https://api.github.com/repos/{repo}/actions/workflows/{wf}/runs"
           f"?per_page=50&created=%3E%3D{since.strftime('%Y-%m-%dT%H:%M:%SZ')}")
    req = urllib.request.Request(url, headers={'Accept': 'application/vnd.github+json',
                                               'Authorization': f'Bearer {token}',
                                               'User-Agent': 'stock-radar-late-guard'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get('workflow_runs', [])


def decide(env, now, fetch=runs_since):
    event = env.get('G_EVENT', '')
    if event != 'schedule':
        return True, f'예약 실행 아님({event or "?"}) — 그대로 진행'
    cron = (env.get('G_SCHEDULE') or '').strip()
    if not cron:
        return True, '예약 cron을 알 수 없음 — 그대로 진행'
    slot = last_slot(cron, now)
    if slot is None:
        return True, f'cron {cron} 예약 시각 계산 실패 — 그대로 진행'
    late = (now - slot).total_seconds() / 60
    max_late = float(env.get('G_MAX_LATE') or 60)
    sk, nk = slot.astimezone(KST), now.astimezone(KST)
    head = f'예약 {sk:%m-%d %H:%M} KST → 지금 {nk:%m-%d %H:%M} KST ({late:.0f}분 늦음)'
    if late <= max_late:
        return True, f'{head} — {max_late:.0f}분 안이라 진행'
    if nk.weekday() < 5 and dt.time(8, 0) <= nk.time() < dt.time(15, 40):
        return False, f'{head} — 장중(평일 08:00~15:40)이라 건너뜀'
    if sk.date() != nk.date():
        return False, f'{head} — 날짜가 바뀌어 건너뜀(그날 몫은 정시 실행기가 맡음)'
    repo, token, wf = env.get('G_REPO'), env.get('G_TOKEN'), env.get('G_WORKFLOW')
    try:
        if wf:
            for r in fetch(repo, wf, slot - dt.timedelta(minutes=5), token):
                if r.get('event') != 'schedule' and r.get('conclusion') != 'cancelled' and str(r.get('id')) != env.get('G_RUN_ID'):
                    return False, f'{head} — 정시 실행({r.get("event")}, {r.get("created_at")})이 이미 있어 건너뜀'
        also, title = env.get('G_ALSO_WORKFLOW'), env.get('G_ALSO_TITLE', '')
        if also:
            lb = float(env.get('G_ALSO_LOOKBACK') or 180)
            for r in fetch(repo, also, slot - dt.timedelta(minutes=lb), token):
                if r.get('conclusion') != 'cancelled' and title in str(r.get('display_title', '')):
                    return False, f'{head} — 통합 실행({r.get("display_title")}, {r.get("created_at")})이 이미 있어 건너뜀'
    except Exception as e:  # 확인 실패면 보수적으로 진행(같은 날·장 밖이므로 덮어써도 안전)
        return True, f'{head} — 이전 실행 확인 실패({e}), 같은 날·장 밖이라 진행'
    return True, f'{head} — 정시 실행이 없어 늦게라도 진행'


def main():
    env = dict(os.environ)
    now = dt.datetime.fromisoformat(env['G_NOW'].replace('Z', '+00:00')) if env.get('G_NOW') else dt.datetime.now(dt.timezone.utc)
    wfref = env.get('GITHUB_WORKFLOW_REF', '')  # owner/repo/.github/workflows/x.yml@refs/heads/main
    if not env.get('G_WORKFLOW'):
        env['G_WORKFLOW'] = wfref.split('@')[0].rsplit('/', 1)[-1] if wfref else ''
    go, reason = decide(env, now)
    print(('▶ ' if go else '⏭️ ') + reason)
    if not go:
        print(f'::notice title=늦은 예약 실행 건너뜀::{reason}')
    for k, v in (('GITHUB_OUTPUT', f'go={"true" if go else "false"}\nreason={reason}\n'),
                 ('GITHUB_STEP_SUMMARY', ('▶ ' if go else '⏭️ ') + reason + '\n')):
        if env.get(k):
            with open(env[k], 'a', encoding='utf-8') as f:
                f.write(v)


if __name__ == '__main__':
    main()
