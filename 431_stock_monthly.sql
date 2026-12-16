-- 종목상세 '5년 월봉' 차트용 월봉 표 — 2026-12-16 bj 승인(기획안 2번: 월봉 + 있는 만큼 수급)
-- 431_monthly_collect.py 가 실행할 때마다 이 파일을 먼저 실행합니다(여러 번 실행해도 안전). 주인만 읽기(daily_price와 같은 방식).
-- 가격은 KIS 월봉 수정주가(FID_ORG_ADJ_PRC=0), 원. 거래대금은 원. 외+기 수급은 저장하지 않고 화면에서 daily_flow(2025-09~)로 계산.
create table if not exists public.stock_monthly (
  code         text not null,
  ym           date not null,          -- 그 달 1일
  last_date    date,                   -- 그 달 마지막 거래일(이번 달은 최근 거래일)
  open         numeric,
  high         numeric,
  low          numeric,
  close        numeric,
  volume       bigint,
  trade_amount bigint,
  collected_at timestamptz default now(),
  primary key (code, ym)
);

do $$
declare t text;
begin
  foreach t in array array['stock_monthly'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon', t);
    execute format('grant select on public.%I to authenticated', t);
    execute format('drop policy if exists "read_owner" on public.%I', t);
    execute format('create policy "read_owner" on public.%I for select to authenticated using ((select public.is_owner()))', t);
    execute format('drop policy if exists "owner_only" on public.%I', t);
    execute format('create policy "owner_only" on public.%I as restrictive for select to authenticated using ((select public.is_owner()))', t);
  end loop;
end $$;
notify pgrst, 'reload schema';
