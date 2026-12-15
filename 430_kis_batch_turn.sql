-- 2026-12-15 bj 승인(개발): KIS 수집 차례표.
-- GitHub concurrency 그룹은 기다리는 실행을 하나만 두어, 새 실행이 오면 기다리던 실행이 취소됐다(12-08~12-15 61번).
-- 이제 수집마다 그룹을 따로 두고, KIS를 쓰기 전 이 표에서 먼저 온 순서대로 차례를 기다린다(한 번에 하나는 그대로).
create table if not exists public.kis_batch_turn (
  key         text primary key,            -- run_id-attempt-워크플로
  who         text not null,               -- 워크플로 파일 이름
  run_url     text,
  queued_at   timestamptz not null default now(),
  seen_at     timestamptz not null default now(),   -- 기다리는 동안 20초마다 갱신. 3분 넘게 끊기면(취소된 실행) 줄에서 빠진 것으로 봄
  started_at  timestamptz,                 -- 차례를 받은 시각
  expires_at  timestamptz,                 -- 이 시각이 지나면 반납 안 해도 다음 차례로 넘어감(잡 시간 제한 + 5분)
  released_at timestamptz
);
create index if not exists kis_batch_turn_live on public.kis_batch_turn (queued_at) where released_at is null;
alter table public.kis_batch_turn enable row level security;
revoke all on public.kis_batch_turn from anon, authenticated;
comment on table public.kis_batch_turn is 'GitHub 수집의 KIS 차례표(서비스 연결 전용). .github/scripts/kis_turn.sh';
