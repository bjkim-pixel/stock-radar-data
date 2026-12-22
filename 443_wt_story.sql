-- 무게수·종가베팅 종합 맨 위 "주도 업종 신호 흐름"(2026-12-22 bj 요청). 443_wt_story.py 가 장 마감 뒤 저장. 항상 1행. 주인만 읽기.
create table if not exists public.wt_story (id int primary key default 1 check (id = 1), d date not null, payload jsonb not null, updated_at timestamptz not null default now());
alter table public.wt_story enable row level security;
revoke all on public.wt_story from anon, authenticated;
grant select on public.wt_story to authenticated;
drop policy if exists "read_owner" on public.wt_story;
create policy "read_owner" on public.wt_story for select to authenticated using ((select public.is_owner()));
