-- 자동매매 성과 맨 위 '전략 비교표' — 2026-12-22 bj 요청. 보여 주기만 하고 매매에는 쓰지 않음.
-- 부를 때마다 왕복 거래(auto_trips)를 새로 계산하므로(약 0.2초) 늘 최신. 로그인한 주인만.
-- 손익은 세금·수수료를 뺀 값(2026-12-23, auto_trips.fee). t = 산 날별 코스피 대비 평균의 t값(같은 날 산 종목은 하루 1건).
create or replace function public.auto_compare(p_kind text default 'paper') returns jsonb
language plpgsql security definer set search_path = public as $$
declare r jsonb;
begin
  if not public.is_owner() then raise exception 'owner only' using errcode = '42501'; end if;
  if p_kind not in ('paper','dry','live') then raise exception 'bad kind'; end if;
  perform public.refresh_auto_trips();
  with t as (
    select sid, (case when status='closed' then pct - coalesce(fee,0) / nullif(buy_amt,0) * 100 end)::numeric p, kospi_pct::numeric k, (realized - coalesce(fee,0))::numeric r, status, (open_ts at time zone 'Asia/Seoul')::date od, (close_ts at time zone 'Asia/Seoul')::date cd
      from auto_trips where kind = p_kind),
  c as (select * from t where status = 'closed'),
  d as (select coalesce(sid,'') s, od, avg(p - k) x from c where k is not null group by 1, 2),
  ds as (select s, count(*) dn, case when count(*) > 2 and stddev(x) > 0 then round(avg(x) / stddev(x) * sqrt(count(*)::numeric), 2) end t from d group by 1),
  a as (select coalesce(sid,'') s, count(*) filter (where status = 'closed') n, count(distinct od) filter (where status = 'closed') days, count(*) filter (where status <> 'closed') holding,
      round(avg(p) filter (where status = 'closed'), 2) avg, round(avg(p - k) filter (where status = 'closed'), 2) ex, round(sum(r) filter (where status = 'closed')) won,
      round(100 * avg((r > 0)::int::numeric) filter (where status = 'closed')) wr, min(od) d0, max(cd) d1 from t group by 1)
  select jsonb_agg(jsonb_build_object('sid', nullif(a.s,''), 'name', case when a.s = '' then '직접 매매' else coalesce(st.name, (select j.strategy_name from auto_journal j where j.strategy_id = a.s and j.strategy_name is not null order by j.trade_date desc limit 1), a.s) end,
      'on', st.enabled, 'n', n, 'days', days, 'holding', holding, 'avg', avg, 'ex', ex, 'won', won, 'wr', wr, 't', ds.t, 'd0', d0, 'd1', d1) order by (a.s = ''), n desc, a.s)
    into r from a left join auto_strategies st on st.id = a.s left join ds on ds.s = a.s;
  return jsonb_build_object('kind', p_kind, 'at', now(), 'rows', coalesce(r, '[]'::jsonb));
end $$;
revoke execute on function public.auto_compare(text) from public, anon;
grant execute on function public.auto_compare(text) to authenticated;
