-- 455_global_ret_fix.sql — 글로벌 상승률 순위(v_global_ret) 보정 (2026-12-27)
--   ① 묵은 시세 제외: g.last_date >= mx.d - 7 → g.last_date = mx.d (시장 기준일과 같은 날 시세가 있는 종목만)
--   ② 레버리지·인버스 자동 판정: 이름 규칙을 ETF(m.is_etf) 에만 적용하고 PostgreSQL 단어 경계(\m…\M)로 좁힘
--      → CART(메이플베어)·RBC(RBC 베어링스) 같은 일반 종목, UUP(…BULLISH…) 오탐 해소.
--        SQQQ·SOXL·NVDL·TBX·1570.T·252670 같은 레버리지·인버스 ETF 판정은 그대로.
--      (KIS ETP 추적배수 etp_chas_erng_rt_dbnb · sgle_item_lvrg_etp_yn 분기는 이름과 무관하게 그대로 둔다.)
--
--   ※ 449_view_fast.sql 이후 운영 DB 의 실제 뷰는 v_global_ret_live 이고, 화면이 읽는 v_global_ret 은
--     vc_global_ret 저장본(5분마다 refresh_view_caches)을 읽는 껍데기다. 그래서 이 파일은
--       · v_global_ret_live 가 있으면 그 뷰만 고친다(없으면 449 이전 DB로 보고 v_global_ret 을 고친다)
--       · 뷰 정의가 바뀌어도 view_src_key(원본 표의 변경 횟수)는 그대로라 저장본이 새 정의를 모른다
--         → vc_meta 의 'grk' 를 지운 뒤 refresh_view_caches() 로 vc_global_ret 을 새로 채운다.
--   ※ PR 초안용 파일 — DB에 직접 실행하지 않았습니다. Supabase SQL Editor(소유자 권한)에서 실행. 여러 번 실행해도 안전.
do $do$
declare tgt text := case when to_regclass('public.v_global_ret_live') is not null
                         then 'public.v_global_ret_live' else 'public.v_global_ret' end;
        def text := $def$
with krd as (select least((select max(trade_date) from public.daily_price where volume > 0),
                          (select max(trade_date) from public.etf_daily where volume > 0)) kd),
kr as (
  select 'KR'::text mkt, case when s.security_type = 'STOCK' then 'STOCK' else s.security_type end kind,
         d.code, s.name, null::text sub, null::text lev, 'KRW'::text ccy,
         d.trade_date, d.close::numeric close, d.trade_amount::numeric amt_krw
  from public.daily_price d join public.stocks s on s.code = d.code
  where d.trade_date >= (select max(trade_date) from public.daily_price) - 105
    and coalesce(s.is_active, true) and d.close > 0 and coalesce(d.volume, 0) > 0
    and not exists (select 1 from public.etf_master e where e.code = d.code)
    and d.trade_date <= (select kd from krd)
), ke as (
  select 'KR', 'ETF', d.code, m.name, coalesce(m.subfield, m.field) sub,
         case when m.flags ~ '인버스' or m.name ~ '인버스|곱버스' then 'I'
              when m.flags ~ '레버리지' or m.name ~ '레버리지|2X|3X' then 'L' end,
         'KRW', d.trade_date, d.close::numeric, d.amount::numeric
  from public.etf_daily d join public.etf_master m on m.code = d.code
  where d.trade_date >= (select max(trade_date) from public.etf_daily where volume > 0) - 105 and d.close > 0 and coalesce(d.volume, 0) > 0
    and d.trade_date <= (select kd from krd)
), us as (
  select case when m.kis_excd in ('NAS','NYS','AMS') then 'US' when m.kis_excd = 'HKS' then 'HK'
              when m.kis_excd = 'TSE' then 'JP' else 'CN' end,
         case when m.is_etf then 'ETF' else 'STOCK' end, d.code, coalesce(m.name_ko, m.name_en, d.code),
         case when m.is_etf then null else coalesce(m.sector_std, m.sector) end,
         case when (m.info->'si'->>'etp_chas_erng_rt_dbnb') ~ '^-?[0-9.]+$' and (m.info->'si'->>'etp_chas_erng_rt_dbnb')::numeric < 0 then 'I'
              when m.is_etf and coalesce(m.name_en, '') ~* '\m(BEAR|INVERSE|SHORT|ULTRASHORT)\M' then 'I'
              when (m.info->'si'->>'etp_chas_erng_rt_dbnb') ~ '^-?[0-9.]+$' and (m.info->'si'->>'etp_chas_erng_rt_dbnb')::numeric > 1 then 'L'
              when m.is_etf and (m.info->'si'->>'sgle_item_lvrg_etp_yn' = 'Y' or coalesce(m.name_en, '') ~* '\m(BULL|ULTRA|ULTRAPRO|2X|3X)\M') then 'L' end,
         m.ccy, d.trade_date, d.close::numeric,
         d.amount * case when m.ccy = 'JPY' and m.krw_rate > 50 then m.krw_rate / 100 else m.krw_rate end
  from public.us_daily d join public.us_master m on m.code = d.code
  where d.trade_date >= (select max(trade_date) from public.us_daily) - 105 and d.close > 0 and coalesce(d.volume, 0) > 0
), u as (select * from kr union all select * from ke union all select * from us),
w as (select u.*, row_number() over (partition by mkt, code order by trade_date desc) rn from u),
g as (
  select mkt, kind, code, max(name) name, max(sub) sub, max(lev) lev, max(ccy) ccy,
         max(trade_date) filter (where rn = 1) last_date, count(*) n,
         max(close) filter (where rn = 1) k1,  max(close) filter (where rn = 2) k2,  max(close) filter (where rn = 3) k3,
         max(close) filter (where rn = 6) k6,  max(close) filter (where rn = 7) k7,
         max(close) filter (where rn = 22) k22, max(close) filter (where rn = 23) k23,
         max(close) filter (where rn = 64) k64, max(close) filter (where rn = 65) k65,
         max(amt_krw) filter (where rn = 1) amt, avg(amt_krw) filter (where rn <= 20) amt20
  from w where rn <= 65 group by mkt, kind, code
), mx as (select mkt, max(last_date) d from g group by mkt)
select g.mkt, g.kind, g.code, g.name,
       case when g.mkt = 'KR' and g.kind <> 'ETF' then coalesce(vs.sector, st.sector_kis, st.sector_krx) else g.sub end sub, g.lev, g.ccy, g.last_date, g.k1 as close,
       round((g.k1 / nullif(g.k2, 0) - 1) * 100, 2)  r1,  round((g.k2 / nullif(g.k3, 0) - 1) * 100, 2)  p1,
       round((g.k1 / nullif(g.k6, 0) - 1) * 100, 2)  r5,  round((g.k2 / nullif(g.k7, 0) - 1) * 100, 2)  p5,
       round((g.k1 / nullif(g.k22, 0) - 1) * 100, 2) r21, round((g.k2 / nullif(g.k23, 0) - 1) * 100, 2) p21,
       round((g.k1 / nullif(g.k64, 0) - 1) * 100, 2) r63, round((g.k2 / nullif(g.k65, 0) - 1) * 100, 2) p63,
       round(g.amt) amt, round(g.amt20) amt20, g.n
from g join mx on mx.mkt = g.mkt
  left join public.stocks st on g.mkt = 'KR' and g.kind <> 'ETF' and st.code = g.code
  left join public.v_stock_sector vs on g.mkt = 'KR' and g.kind <> 'ETF' and vs.code = g.code
where g.last_date = mx.d;   -- 2026-12-27: 기준일과 같은 날 시세가 있는 종목만 (묵은 시세·거래정지·상장폐지 제외)
$def$;
begin
  execute format('create or replace view %s with (security_invoker = true) as %s', tgt, def);
  if tgt = 'public.v_global_ret_live' then
    execute 'grant select on public.v_global_ret_live to authenticated';
  else
    execute 'grant select on public.v_global_ret to authenticated';
  end if;
  -- 뷰 정의만 바꾸면 view_src_key 는 그대로 → 저장본(vc_global_ret)을 강제로 다시 채운다
  if to_regclass('public.vc_meta') is not null and to_regprocedure('public.refresh_view_caches()') is not null then
    delete from public.vc_meta where name = 'grk';
    perform public.refresh_view_caches();
  end if;
end $do$;
notify pgrst, 'reload schema';
