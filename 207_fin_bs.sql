-- 재무 건전성(분기): 재무상태표 주요 항목 + 현금흐름(영업현금흐름·설비투자) — DART fnlttSinglAcntAll, 단위 억원
-- 부채비율 = liab/equity, 유동비율 = cur_assets/cur_liab, 순현금(추정) = cash - debt, FCF = ocf - capex (화면에서 계산)
create table if not exists public.stock_fin_bs (
  code text not null, period text not null,            -- 'YYYYMM' 분기말
  fs_div text, rcept_no text,
  assets numeric, liab numeric, equity numeric, equity_p numeric,
  cur_assets numeric, cur_liab numeric,
  cash numeric,          -- 현금및현금성자산 + 단기금융상품
  debt numeric,          -- 차입금·사채 합계(리스부채 제외, 추정)
  ocf numeric, capex numeric,           -- 해당 분기 3개월(누적 차이)
  ocf_ttm numeric, capex_ttm numeric,   -- 최근 4분기 합
  updated_at timestamptz not null default now(), primary key (code, period));
alter table public.stock_fin_bs enable row level security;
drop policy if exists "public read" on public.stock_fin_bs;
create policy "public read" on public.stock_fin_bs for select using (true);
do $$ begin
  revoke insert, update, delete, truncate, trigger, references on public.stock_fin_bs from anon, authenticated;
  grant select on public.stock_fin_bs to anon, authenticated;
exception when undefined_object then null; end $$;
