"""저녁 안전망(2026-12-15 bj 승인·개발): 오늘(KST) 한 번도 성공하지 못한 저녁 수집만 다시 실행 요청.
- 지금 돌거나 기다리는 실행이 있으면 건너뜀(곧 끝날 것이므로).
- 통합 실행기(run_pipeline)로 돈 성공도 인정(잡 이름으로 확인).
- DRY=true 이면 무엇을 다시 돌릴지 보고만 함.
"""
import os, json, subprocess, datetime
KST = datetime.timezone(datetime.timedelta(hours=9))
DRY = os.environ.get("DRY", "false") == "true"
REPO = os.environ["GITHUB_REPOSITORY"]
# 워크플로 파일 → (run_pipeline 안에서의 잡 이름 앞부분, 이 시각(KST) 뒤의 성공만 오늘 저녁 몫으로 인정)
# 글로벌은 아침 06:30에 미국 마감분도 돌기 때문에 16시 뒤 성공만 셈. 시간봉은 마지막 20:05 실행 몫(18~19시 봉).
# 저녁 묶음은 19:30 시작 — 2026-12-23: 배당·KIS추정 기준을 20→19시로(묶음이 빨라져 20시 전에 끝나면 괜히 다시 돌리게 됨), 저녁 묶음 전체로 넓힘
TARGETS = {
    "global_collect.yml":   ("상시3 글로벌시황·ETF", 16),
    "sw_engine.yml":        (None, 16),
    "daily_summary_trigger.yml": (None, 16),
    "hourly_collect.yml":   (None, 20),
    "semi_short.yml": ("반도체 공매도·신용(KIS)", 19),
    "dividend_collect.yml": ("배당 일정", 19),
    "kis_est27.yml": ("KIS 추정실적 2027E", 19),
    "monthly_collect.yml": ("5년 월봉(KIS)", 19),
    "lt_collect.yml": ("장기 투자 종가(KIS)", 19),
    "market_warn.yml": ("시장경보·단기과열·VI", 19),
    "semi_collect.yml": ("반도체 추종 선물(KRX)", 19),
    "semi_hold.yml": ("반도체 외국인 보유율", 19),
    "earnings_est.yml": ("실적·예상실적", 19),
    "dart_collect.yml": ("DART 공시", 19),
    "gov_collect.yml": ("지배구조", 19),
    "smx_state.yml": ("스마트머니 매집·이탈 상태(계산)", 19),
    "market_events.yml": ("시장 이벤트(장마감 뒤 공시)", 19),
    "g_shadow.yml": ("가상 추적: 주도주 종가 진입 G", 19),
    "prep_signal.yml": ("가상 추적: 준비 신호", 19),
}
def gh(*a):
    return json.loads(subprocess.run(["gh", "api", *a], capture_output=True, text=True, check=True).stdout)

now = datetime.datetime.now(KST)
start = now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
out = [f"# 저녁 안전망 {now:%Y-%m-%d %H:%M} KST" + (" (보고만)" if DRY else ""), ""]

def since(h):
    return now.replace(hour=h, minute=0, second=0, microsecond=0).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

pipe_ok = set()
for r in gh(f"repos/{REPO}/actions/workflows/run_pipeline.yml/runs?created=%3E%3D{start}&per_page=50")["workflow_runs"]:
    for j in gh(f"repos/{REPO}/actions/runs/{r['id']}/jobs?per_page=100")["jobs"]:
        if j.get("conclusion") == "success":
            for wf, (label, h) in TARGETS.items():
                if label and j["name"].startswith(label) and (j.get("started_at") or "") >= since(h):
                    pipe_ok.add(wf)

for wf in TARGETS:
    runs = gh(f"repos/{REPO}/actions/workflows/{wf}/runs?created=%3E%3D{start}&per_page=50")["workflow_runs"]
    runs = [r for r in runs if r["head_branch"] == "main"]
    ok = [r for r in runs if r["conclusion"] == "success" and r["created_at"] >= since(TARGETS[wf][1])]
    live = [r for r in runs if r["status"] in ("queued", "in_progress", "waiting", "pending", "requested")]
    summary = ", ".join(f"{(r['conclusion'] or r['status'])}" for r in runs) or "실행 없음"
    if ok or wf in pipe_ok:
        out.append(f"- {wf}: 오늘 {TARGETS[wf][1]}시 뒤 성공 있음 — 그대로 ({summary}{' + 통합 실행기' if wf in pipe_ok else ''})")
    elif live:
        out.append(f"- {wf}: 지금 돌거나 기다리는 중 — 건너뜀 ({summary})")
    else:
        if not DRY:
            subprocess.run(["gh", "workflow", "run", wf, "--ref", "main", "--repo", REPO], check=False)
        out.append(f"- {wf}: 오늘 {TARGETS[wf][1]}시 뒤 성공 없음 → {'다시 돌릴 대상' if DRY else '다시 실행 요청함'} ({summary})")

print("\n".join(out))
open("safety_net_report.md", "w").write("\n".join(out) + "\n")
