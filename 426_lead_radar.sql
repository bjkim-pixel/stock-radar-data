-- 글로벌 주도주 레이더(2026-12-22): 화면용 하루 1행 묶음 + 추천 성적 기록. 계산은 426_lead_radar.py
create table if not exists public.lead_radar (
  d date primary key, payload jsonb not null, updated_at timestamptz not null default now());
create table if not exists public.lead_signal (
  d date not null, code text not null, name text, sector text, kind text not null,          -- new 출발 / re 재신호
  src text not null default 'live',                                                          -- hist 과거 재현 / live 실제 기록
  close numeric, us21 numeric, us63 numeric, inst20 numeric, frn20 numeric, amt_x numeric, mkt_ok boolean,
  entry numeric, r5 numeric, r20 numeric, r60 numeric, m5 numeric, m20 numeric, m60 numeric, -- r=다음날 시가 매수 뒤 수익률, m=같은 기간 전체 평균
  updated_at timestamptz not null default now(), primary key (d, code));
do $$ declare t text; begin
  foreach t in array array['lead_radar','lead_signal'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists read_owner on public.%I', t);
    execute format('create policy read_owner on public.%I for select using ((select is_owner()))', t);
    execute format('revoke all on public.%I from anon, authenticated', t);
    execute format('grant select on public.%I to authenticated', t);
  end loop; end $$;
