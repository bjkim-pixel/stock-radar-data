-- 자동매매 왕복 거래 기록(2026-12-11, 수익 고도화 A 측정 기반 정비)
-- · 체결 표(paper/dry/live_fills)에 전략 ID(sid) 컬럼 추가 — 릴레이 서버가 매수·매도 체결 모두에 남김(없어도 서버는 그냥 기록 없이 동작, opt-col.js)
-- · auto_trips: 보유 0 → 0 을 한 번의 매매로 묶은 1행 = 진입·청산·보유시간·실현손익·수익률·청산 사유·MFE/MAE·같은 기간 코스피
--   전략은 체결 sid → 없으면 매수 주문 출처(origin 'auto:<전략>') 순. 둘 다 없으면 직접 매매(sid null)
--   버전은 그날 일지(auto_journal)의 strategy_version. MFE/MAE 는 auto_config 'excursion'(최근 80건만 보관)에서 — 한번 붙으면 유지
-- · refresh_auto_trips(): 전체를 다시 계산해 upsert(몇백 행 수준). 여러 번 실행해도 안전
alter table public.paper_fills add column if not exists sid text;
alter table public.dry_fills   add column if not exists sid text;
alter table public.live_fills  add column if not exists sid text;

create table if not exists public.auto_trips (
  trip_id text primary key,
  kind text not null,            -- paper | dry | live
  code text not null, name text,
  sid text, sid_src text,        -- fill | order | manual
  ver int,
  open_ts timestamptz not null, close_ts timestamptz,
  status text not null,          -- closed | open
  qty bigint, buy_amt numeric, sell_amt numeric, realized numeric, pct numeric,
  hold_min int, exit_reason text, n_buys int, n_sells int,
  mfe numeric, mae numeric, exc_src text,
  kospi_pct numeric,
  updated_at timestamptz not null default now()
);
alter table public.auto_trips enable row level security;
create index if not exists auto_trips_close_idx on public.auto_trips (close_ts);

-- 2026-12-23: fee = 세금·수수료 추정(원). 매도 0.20%(증권거래세+농특세, ETF 는 0) + 매수·매도 수수료 각 0.015%. 손익 표시는 realized − fee
alter table public.auto_trips add column if not exists fee numeric;

create or replace function public.refresh_auto_trips() returns int
language plpgsql set search_path = public as $$
declare n int;
begin
  with f as (
    select 'paper'::text kind, f.id, f.ts, f.code, f.side, f.qty, f.amount, f.realized, f.reason, f.sid, o.origin, o.name
      from paper_fills f left join paper_orders o on o.id = f.order_id
    union all
    select 'dry', f.id, f.ts, f.code, f.side, f.qty, f.amount, f.realized, f.reason, f.sid, o.origin, o.name
      from dry_fills f left join dry_orders o on o.id = f.order_id
    union all
    select 'live', f.id, f.ts, f.code, f.side, f.qty, f.amount, f.realized, f.reason, f.sid, o.origin, o.name
      from live_fills f left join live_orders o on o.id = f.order_id
  ), s as (
    select *, sum(case when side = 'buy' then qty else -qty end) over (partition by kind, code order by ts, id) cum from f
  ), s2 as (
    select *, coalesce(lag(cum) over (partition by kind, code order by ts, id), 0) prev from s
  ), s3 as (
    select *, sum(case when side = 'buy' and prev <= 0 then 1 else 0 end) over (partition by kind, code order by ts, id) tn from s2
  ), t as (
    select kind, code, tn,
      (array_agg(id order by ts, id))[1] first_id,
      max(name) name,
      (array_agg(sid order by ts, id) filter (where side = 'buy' and sid is not null))[1] sid_fill,
      (array_agg(substring(origin from '^auto:(.+)$') order by ts, id) filter (where side = 'buy' and origin ~ '^auto:.+'))[1] sid_order,
      min(ts) open_ts, max(ts) last_ts,
      (array_agg(cum order by ts desc, id desc))[1] end_qty,
      sum(qty) filter (where side = 'buy') qty,
      coalesce(sum(amount) filter (where side = 'buy'), 0) buy_amt,
      coalesce(sum(amount) filter (where side = 'sell'), 0) sell_amt,
      coalesce(sum(realized) filter (where side = 'sell'), 0) realized,
      count(*) filter (where side = 'buy') n_buys,
      count(*) filter (where side = 'sell') n_sells,
      (array_agg(reason order by ts desc, id desc) filter (where side = 'sell'))[1] exit_reason
    from s3 where tn > 0
    group by kind, code, tn
  ), x as (
    select t.*, coalesce(sid_fill, sid_order) sid,
      case when sid_fill is not null then 'fill' when sid_order is not null then 'order' else 'manual' end sid_src,
      case when end_qty <= 0 then 'closed' else 'open' end status,
      (open_ts at time zone 'Asia/Seoul')::date od,
      (case when end_qty <= 0 then last_ts else now() end at time zone 'Asia/Seoul')::date cd
    from t
  ), exc as (
    select e->>'code' k, (e->>'since')::date since, (e->>'to')::date dto, (e->>'avg')::numeric avg, (e->>'hi')::numeric hi, (e->>'lo')::numeric lo
      from auto_config c, jsonb_array_elements(c.value->'done') e where c.key = 'excursion'
    union all
    select p.key, (p.value->>'since')::date, null, (p.value->>'avg')::numeric, (p.value->>'hi')::numeric, (p.value->>'lo')::numeric
      from auto_config c, jsonb_each(c.value->'pos') p where c.key = 'excursion'
  ), y as (
    select x.*,
      (select max(j.strategy_version) from auto_journal j where j.strategy_id = x.sid and j.trade_date = x.od) ver,
      e.avg e_avg, e.hi e_hi, e.lo e_lo,
      (select k1.index_close from market_daily k1 where k1.market = 'KOSPI' and k1.trade_date < x.od order by k1.trade_date desc limit 1) k0,
      (select k2.index_close from market_daily k2 where k2.market = 'KOSPI' and k2.trade_date <= x.cd order by k2.trade_date desc limit 1) k1
    from x
    left join lateral (
      select * from exc where exc.k = case when x.kind = 'paper' then x.code else x.code || '@' || x.kind end
        and exc.since = x.od and (exc.dto is null or exc.dto >= x.cd - 1) order by exc.dto desc nulls first limit 1
    ) e on true
  ), y2 as (   -- 2026-12-23: 최고·최저 수익 = 산 날 기록 + 다음 날~청산 전날 일봉 고저 + 매도 체결가(기록이 매일 새로 시작해 첫날 값만 남던 것 보완)
    select y.*, (y.buy_amt / nullif(y.qty, 0)) bavg, dd.hi d_hi, dd.lo d_lo, ss.hi s_hi, ss.lo s_lo
    from y
    left join lateral (select max(p.high) hi, min(nullif(p.low, 0)) lo from daily_price p where p.code = y.code and p.trade_date > y.od and p.trade_date < y.cd + (y.status = 'open')::int) dd on true
    left join lateral (select max(s3.amount / nullif(s3.qty, 0)) hi, min(s3.amount / nullif(s3.qty, 0)) lo from s3 where s3.kind = y.kind and s3.code = y.code and s3.tn = y.tn and s3.side = 'sell') ss on true
  )
  insert into auto_trips as a (trip_id, kind, code, name, sid, sid_src, ver, open_ts, close_ts, status, qty, buy_amt, sell_amt, realized, pct,
                               hold_min, exit_reason, n_buys, n_sells, mfe, mae, exc_src, kospi_pct, fee, updated_at)
  select kind || '|' || code || '|' || first_id, kind, code, name, sid, sid_src, ver, open_ts,
    case when status = 'closed' then last_ts end, status, qty, round(buy_amt), round(sell_amt), round(realized),
    case when status = 'closed' and sell_amt - realized > 0 then round(realized / (sell_amt - realized) * 100, 2) end,
    case when status = 'closed' then round(extract(epoch from last_ts - open_ts) / 60)::int end,
    exit_reason, n_buys, n_sells,
    round((nullif(greatest(coalesce(e_hi / nullif(e_avg, 0), 0), coalesce(d_hi / bavg, 0), coalesce(s_hi / bavg, 0)), 0) - 1) * 100, 2),
    round((nullif(least(coalesce(e_lo / nullif(e_avg, 0), 9), coalesce(d_lo / bavg, 9), coalesce(s_lo / bavg, 9)), 9) - 1) * 100, 2),
    case when d_hi is not null then 'daily' when e_avg > 0 then 'rec' else 'fill' end,
    case when k0 > 0 and k1 > 0 then round((k1 / k0 - 1) * 100, 2) end,
    round((buy_amt + sell_amt) * 0.00015 + case when exists (select 1 from etf_master m where m.code = y2.code) or name ~ '^(KODEX|TIGER|ACE|SOL|RISE|PLUS|HANARO) ' then 0 else sell_amt * 0.002 end),
    now()
  from y2
  on conflict (trip_id) do update set
    name = excluded.name, sid = excluded.sid, sid_src = excluded.sid_src, ver = coalesce(excluded.ver, a.ver),
    close_ts = excluded.close_ts, status = excluded.status, qty = excluded.qty, buy_amt = excluded.buy_amt, sell_amt = excluded.sell_amt,
    realized = excluded.realized, pct = excluded.pct, hold_min = excluded.hold_min, exit_reason = excluded.exit_reason,
    n_buys = excluded.n_buys, n_sells = excluded.n_sells,
    mfe = coalesce(excluded.mfe, a.mfe), mae = coalesce(excluded.mae, a.mae), exc_src = coalesce(excluded.exc_src, a.exc_src),
    kospi_pct = excluded.kospi_pct, fee = excluded.fee, updated_at = now();
  get diagnostics n = row_count;
  return n;
end $$;
revoke all on function public.refresh_auto_trips() from public, anon, authenticated;
notify pgrst, 'reload schema';
