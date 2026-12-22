-- 글로벌 주도주 레이더 2단계(2026-12-22): 제미나이 의견 + 미국 좁은 테마 ↔ 한국 종목 연결(승인제). 계산은 427_lead_ai.py
alter table public.lead_radar add column if not exists ai jsonb;
alter table public.lead_signal add column if not exists via text;   -- 승인한 좁은 테마 덕분에 나온 신호면 그 ETF(업종 신호와 성적을 섞지 않으려고)
create table if not exists public.lead_theme_map (
  etf text not null, code text not null, name text not null, reason text, src jsonb,
  status text not null default 'proposed' check (status in ('proposed','approved','rejected','none')),   -- none = 제안할 종목을 못 찾은 테마 표시(code '-')
  created_at timestamptz not null default now(), decided_at timestamptz, primary key (etf, code));
alter table public.lead_theme_map enable row level security;
drop policy if exists read_owner on public.lead_theme_map;
create policy read_owner on public.lead_theme_map for select using ((select is_owner()));
drop policy if exists update_owner on public.lead_theme_map;
create policy update_owner on public.lead_theme_map for update using ((select is_owner())) with check ((select is_owner()) and status in ('proposed','approved','rejected'));
revoke all on public.lead_theme_map from anon, authenticated;
grant select on public.lead_theme_map to authenticated;
grant update (status, decided_at) on public.lead_theme_map to authenticated;
