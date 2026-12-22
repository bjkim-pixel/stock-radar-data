-- 주도주 상황판(2026-12-22): 화면이 업종·내 테마·종목 순위를 바로 계산할 바탕 자료. 항상 1행만 유지. 만드는 곳 = 429_lead_board.py
create table if not exists public.lead_board (id int primary key default 1 check (id = 1), d date not null, payload jsonb not null, updated_at timestamptz not null default now());
alter table public.lead_board enable row level security;
drop policy if exists read_owner on public.lead_board;
create policy read_owner on public.lead_board for select using ((select is_owner()));
revoke all on public.lead_board from anon, authenticated;
grant select on public.lead_board to authenticated;
