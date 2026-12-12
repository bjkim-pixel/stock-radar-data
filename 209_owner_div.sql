-- 4단계: DART 사업보고서 배당 3년표 / 최대주주·특수관계인 합계 지분 추이(분기·반기·사업보고서 기준일별)
create table if not exists public.stock_div_dart (
  code text not null, year int not null,
  dps numeric,        -- 보통주 주당 현금배당금(원, 연간 합)
  payout numeric,     -- 현금배당성향(%), 연결 우선
  yield numeric,      -- 보통주 현금배당수익률(%)
  total numeric,      -- 현금배당금총액(억원)
  rcept_no text, updated_at timestamptz not null default now(), primary key (code, year));
create table if not exists public.gov_owner_hist (
  code text not null, stlm_dt date not null, rcept_no text,
  rate numeric,       -- 최대주주와 특수관계인 합계 지분율(%, 보통주)
  shares bigint, top_nm text, top_rate numeric,
  updated_at timestamptz not null default now(), primary key (code, stlm_dt));
do $$
declare t text;
begin
  foreach t in array array['stock_div_dart','gov_owner_hist'] loop
    execute format('alter table public.%I enable row level security',t);
    execute format('drop policy if exists "public read" on public.%I',t);
    execute format('create policy "public read" on public.%I for select using (true)',t);
    begin
      execute format('revoke insert, update, delete, truncate, trigger, references on public.%I from anon, authenticated',t);
      execute format('grant select on public.%I to anon, authenticated',t);
    exception when undefined_object then null;
    end;
  end loop;
end $$;
