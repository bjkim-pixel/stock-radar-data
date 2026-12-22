-- 돈의 순환(글로벌 시황 > 시장 사계 맨 위) — 2026-12-22 bj 승인. 440_liquidity.py가 하루 한 번 저장.
-- 하루 1행. payload(화면용 전체)는 최신 행에만 두고 지난 행은 구도와 핵심 수치(v)만 남겨 용량을 작게 유지. 주인만 읽기.
create table if not exists public.liq_state (
  d          date primary key,          -- 기준일(미국 금리 자료의 마지막 날)
  state      text not null,             -- 예: 인상·벌어짐
  stage      int  not null,             -- 순환 1~4
  v          jsonb not null,            -- 핵심 수치
  payload    jsonb,                     -- 화면용 전체(최신 행만)
  updated_at timestamptz default now()
);
alter table public.liq_state enable row level security;
revoke all on public.liq_state from anon, authenticated;
grant select on public.liq_state to authenticated;
drop policy if exists "read_owner" on public.liq_state;
create policy "read_owner" on public.liq_state for select to authenticated using ((select public.is_owner()));
drop policy if exists "owner_only" on public.liq_state;
create policy "owner_only" on public.liq_state as restrictive for select to authenticated using ((select public.is_owner()));

-- 정시 실행: 화~토 08:20 KST (432_gh_dispatch.sql의 실행기 사용)
select cron.schedule('ghd_liquidity', '20 23 * * 1-5', $$select public.gh_dispatch('liquidity.yml','{"dry":"false"}')$$);

-- 화면의 [업데이트] 버튼: 로그인한 주인만, 이 작업 하나만, 3분에 한 번만 부를 수 있음
create or replace function public.liq_refresh() returns jsonb language plpgsql security definer set search_path = '' as $$
declare rid bigint;
begin
  if not public.is_owner() then raise exception 'owner only' using errcode = '42501'; end if;
  perform pg_advisory_xact_lock(440440);
  if exists (select 1 from public.gh_dispatch_log where workflow = 'liquidity.yml' and request_id is not null and at > now() - interval '3 minutes') then
    return jsonb_build_object('ok', true, 'already', true);
  end if;
  rid := public.gh_dispatch('liquidity.yml', '{"dry":"false"}'::jsonb);
  return jsonb_build_object('ok', rid is not null, 'already', false);
end $$;
revoke execute on function public.liq_refresh() from public, anon;
grant execute on function public.liq_refresh() to authenticated;
