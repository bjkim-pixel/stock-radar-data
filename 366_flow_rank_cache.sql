-- 수급 순위 하루 한 번 미리 계산(2026-12-11)
-- 화면(오늘의 종목·스크리너 등)이 열릴 때마다 rpc/flow_rank_on(d)를 불러 260거래일 수급을 다시 순위 매기던 것을
-- 장 마감 후처리(post_compute)에서 한 번 계산해 이 표에 담아 둠. 화면은 이 표를 먼저 읽고, 그날 행이 없으면 예전처럼 rpc 호출.
-- 2026-12-23: 하루치만 두던 것을 최근 20거래일로 늘림(지난 날짜를 열면 매번 다시 계산하다 8초 제한에 걸리던 문제).
--   지난 날짜는 매일 두 개씩(직전 거래일 + 가장 오래전에 계산한 날) 다시 계산해 고친 수급이 반영되게 함.
create table if not exists public.flow_rank_daily (
  code text not null,
  trade_date date not null,
  foreign_rank bigint, inst_rank bigint, fin_inv_rank bigint, inv_trust_rank bigint, pension_rank bigint,
  pe_rank bigint, individual_rank bigint, corp_other_rank bigint, combo_rank bigint,
  foreign_total bigint, inst_total bigint, fin_inv_total bigint, inv_trust_total bigint, pension_total bigint,
  pe_total bigint, individual_total bigint, corp_other_total bigint, combo_total bigint,
  computed_at timestamptz not null default now(),
  primary key (trade_date, code)
);
alter table public.flow_rank_daily enable row level security;
drop policy if exists "public read" on public.flow_rank_daily;
create policy "public read" on public.flow_rank_daily for select using (true);
revoke insert, update, delete, truncate, trigger, references on public.flow_rank_daily from anon, authenticated;
grant select on public.flow_rank_daily to anon, authenticated;

-- 하루치(d)를 통째로 교체. 반환: 넣은 행 수. 서비스 키·DB 직접 연결로만 실행.
create or replace function public.refresh_flow_rank_day(d date) returns integer
language plpgsql security definer set search_path = public as $$
declare n int;
begin
  drop table if exists pg_temp._fr;
  create temp table _fr as select * from public.flow_rank_on(d);
  select count(*) into n from _fr;
  if n > 0 then   -- 그날 수급이 아직 없으면 기존 표 유지
    delete from public.flow_rank_daily where trade_date = d;
    insert into public.flow_rank_daily (code, trade_date, foreign_rank, inst_rank, fin_inv_rank, inv_trust_rank, pension_rank,
           pe_rank, individual_rank, corp_other_rank, combo_rank, foreign_total, inst_total, fin_inv_total, inv_trust_total,
           pension_total, pe_total, individual_total, corp_other_total, combo_total)
    select code, trade_date, foreign_rank, inst_rank, fin_inv_rank, inv_trust_rank, pension_rank,
           pe_rank, individual_rank, corp_other_rank, combo_rank, foreign_total, inst_total, fin_inv_total, inv_trust_total,
           pension_total, pe_total, individual_total, corp_other_total, combo_total
    from _fr;
  end if;
  drop table _fr;
  return n;
end $$;
revoke all on function public.refresh_flow_rank_day(date) from public, anon, authenticated;

-- 최근 거래일 + 빠진 날 전부 + 가장 오래전에 계산한 지난 날 2개를 갱신하고 20거래일 밖은 지움. 반환: 최근 거래일 행 수.
create or replace function public.refresh_flow_rank_daily() returns integer
language plpgsql security definer set search_path = public as $$
declare ds date[]; x date; n int;
begin
  select array_agg(t.trade_date order by t.trade_date desc) into ds
    from (select distinct dp.trade_date from daily_price dp where dp.trade_date > current_date - 60 order by 1 desc limit 20) t;
  if ds is null then return 0; end if;
  n := public.refresh_flow_rank_day(ds[1]);
  for x in select u from unnest(ds[2:]) u where not exists (select 1 from flow_rank_daily r where r.trade_date = u) loop
    perform public.refresh_flow_rank_day(x);
  end loop;
  for x in select r.trade_date from flow_rank_daily r where r.trade_date = any(ds[2:]) group by 1
           order by (r.trade_date = ds[2]) desc, min(r.computed_at) limit 2 loop
    perform public.refresh_flow_rank_day(x);
  end loop;
  delete from public.flow_rank_daily where trade_date <> all(ds);
  return n;
end $$;
revoke all on function public.refresh_flow_rank_daily() from public, anon, authenticated;
