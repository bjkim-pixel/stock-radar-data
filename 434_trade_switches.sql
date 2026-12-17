-- 434_trade_switches.sql — 매매 서버 안전 스위치 3개(긴급정지·실전주문·실전잠금) 최근 기록을 한 번에 (2026-12-17)
-- 매매 서버가 15초마다 trade_audit 을 3번 읽던 것(하루 약 1.7만 요청)을 1번으로 줄여 Supabase 전송량 절감.
-- 결과 모양: {"kill":{"event","ts"}|null, "real":{...}|null, "lock":{...}|null} — 예전 3개 조회의 [0] 행과 같은 값.
-- 서버는 이 함수가 없거나 실패하면 1시간 동안 예전 3개 조회로 돌아간다(trade.js readSwitches).
-- 매매 기록이라 서버(service_role)만 실행 가능.
create or replace function public.trade_switches() returns json
language sql stable security invoker set search_path = public, pg_catalog as $$
  select json_build_object(
    'kill', (select json_build_object('event', event, 'ts', ts) from trade_audit
              where event in ('kill','resume') order by ts desc limit 1),
    'real', (select json_build_object('event', event, 'ts', ts) from trade_audit
              where event in ('real_on','real_off') order by ts desc limit 1),
    'lock', (select json_build_object('event', event, 'ts', ts) from trade_audit
              where event in ('real_lock','real_unlock') order by ts desc limit 1))
$$;
revoke all on function public.trade_switches() from public;
do $$ begin revoke all on function public.trade_switches() from anon, authenticated;
exception when undefined_object then null; end $$;
grant execute on function public.trade_switches() to service_role;
