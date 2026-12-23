#!/usr/bin/env bash
# KIS 수집 차례표(430_kis_batch_turn.sql) — 2026-12-15
#   wait    : 줄 서기 → 앞 차례가 끝날 때까지 20초마다 확인 → 차례를 받으면 끝남. 최대 MAX_WAIT분 넘으면 실패(저녁 안전망이 다시 돌림)
#   release : 차례 반납(잡 마지막 단계, if: always())
#   순서   : 먼저 온 순서. 단 장마감 수집(daily_collect)은 기다리는 줄 맨 앞으로(2026-12-23) — 계산·AI 브리핑이 모두 이걸 기다림
# 환경변수: SUPABASE_DB_URL, TURN_WHO(워크플로 이름), TURN_HOLD(분), TURN_MAX_WAIT(분, 기본 90)
set -uo pipefail
MODE="${1:-wait}"
WHO="${TURN_WHO:?TURN_WHO 필요}"
KEY="${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-1}-${WHO}"
HOLD="${TURN_HOLD:-60}"; MAX_WAIT="${TURN_MAX_WAIT:-90}"
URL="${GITHUB_SERVER_URL:-}/${GITHUB_REPOSITORY:-}/actions/runs/${GITHUB_RUN_ID:-0}"
# psql 변수(:'k' 등)는 -c 에서는 바뀌지 않아 SQL은 항상 표준입력으로 넘김
q() { psql "$SUPABASE_DB_URL" -v ON_ERROR_STOP=1 -qtA -v k="$KEY" -v w="$WHO" -v u="$URL" -v h="$HOLD"; }

if [ "$MODE" = "release" ]; then
  echo "update kis_batch_turn set released_at=now() where key=:'k' and released_at is null;" | q \
    && echo "KIS 차례 반납: $KEY" || echo "::warning::KIS 차례 반납 실패 — 3분 뒤 저절로 풀림"
  exit 0
fi

# 줄 서기(같은 실행을 다시 돌리면 새 줄로). 7일 지난 기록은 정리.
for i in 1 2 3; do
  q <<'SQL' && break
delete from kis_batch_turn where queued_at < now() - interval '7 days';
insert into kis_batch_turn(key, who, run_url) values (:'k', :'w', :'u')
on conflict (key) do update set queued_at=now(), seen_at=now(), started_at=null, expires_at=null, released_at=null;
SQL
  echo "::warning::차례표 연결 실패($i/3)"; sleep 10
  [ "$i" = 3 ] && { echo "::warning::차례표를 쓸 수 없어 기다리지 않고 진행(예전처럼 동시 실행 가능)"; exit 0; }
done

START=$(date +%s); LAST=0
while :; do
  R=$(q 2>&1 <<'SQL'
begin;
lock table kis_batch_turn in share row exclusive mode;
update kis_batch_turn set seen_at=now() where key=:'k';
update kis_batch_turn t set started_at=now(), expires_at=now() + make_interval(mins => :h::int)
 where t.key=:'k'
   and not exists (select 1 from kis_batch_turn a where a.started_at is not null and a.released_at is null
                     and a.expires_at > now() and a.seen_at > now() - interval '3 minutes')
   and t.key = (select b.key from kis_batch_turn b where b.started_at is null and b.released_at is null
                  and b.seen_at > now() - interval '3 minutes' order by (b.who='daily_collect') desc, b.queued_at, b.key limit 1)
returning 'go';
commit;
SQL
)
  if echo "$R" | grep -qx go; then
    echo "KIS 차례 받음: $WHO (기다린 시간 $(( ($(date +%s)-START)/60 ))분, 최대 ${HOLD}분 사용)"
    # 차례를 쥔 동안 1분마다 살아 있다고 표시(잡이 취소·중단되면 이 표시가 끊겨 3분 뒤 다음 차례로 넘어감).
    # 백그라운드 프로세스는 잡이 끝날 때 러너가 정리함.
    ( while sleep 60; do echo "update kis_batch_turn set seen_at=now() where key=:'k' and released_at is null;" | q >/dev/null 2>&1; done ) >/dev/null 2>&1 &
    disown || true
    exit 0
  fi
  NOW=$(date +%s)
  if [ $((NOW-START)) -ge $((MAX_WAIT*60)) ]; then
    echo "update kis_batch_turn set released_at=now() where key=:'k';" | q || true
    echo "::error::KIS 차례를 ${MAX_WAIT}분 기다려도 못 받음 — 이번 실행은 건너뜀(저녁 안전망이 다시 요청)"; exit 1
  fi
  if [ $((NOW-LAST)) -ge 300 ]; then
    LAST=$NOW
    echo "KIS 차례 기다리는 중($(( (NOW-START)/60 ))분): $(echo "select coalesce(string_agg(who || case when started_at is not null then '(실행 중)' else '' end, ', ' order by coalesce(started_at, queued_at)), '-') from kis_batch_turn where released_at is null and seen_at > now() - interval '3 minutes' and (started_at is null or expires_at > now());" | q 2>&1 | tail -1)"
  fi
  sleep "${TURN_POLL:-20}"
done
