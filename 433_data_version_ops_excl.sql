-- 433_data_version_ops_excl.sql — 웹 화면 요청 캐시가 다시 먹도록 data_version 제외 목록 확대 (2026-12-17)
-- 문제: 매매 서버(릴레이)가 engine_lock(15초마다)·auto_*·trade_audit·paper_*·live_* 등을 계속 써서
--       data_version이 수시로 바뀜 → 브라우저 캐시가 거의 안 맞음(24h 데이터 요청 2,575건 중 고유 주소 665개).
-- 해결: 화면이 직접 읽지 않는 매매·운영 표를 버전 합계에서 뺀다. (의존 뷰 없음 확인 2026-12-17)
--       화면이 직접 읽는 live_all_snap·intraday_hourly·ai_brief 는 클라이언트 QC_SKIP 로 항상 새로 받음.
-- 되돌리기: 128_data_version.sql 을 다시 실행.
create or replace function data_version() returns text
language sql stable security definer set search_path = public, pg_catalog as $$
  select coalesce(sum(n_tup_ins + n_tup_upd + n_tup_del), 0)::text
  from pg_stat_user_tables
  where schemaname = 'public'
    and relname not in (
      -- 화면(릴레이)이 직접 쓰는 사용자 표 (128 원래 목록)
      'access_log','journal_entries','journal_images','my_watchlist',
      'push_subscriptions','alert_targets','kis_token','watchlist','trades',
      -- 매매 서버·운영 기록 (433 추가)
      'engine_lock','trade_audit','positions','kis_batch_turn','ai_brief_perf','push_log',
      'gh_dispatch_log','ingest_log','_anon_lock_list','auth_audit','sw_alert_log','etf_alert_log',
      'intraday_hourly','live_all_snap')
    and relname not like 'auto\_%'
    and relname not like 'paper\_%'
    and relname not like 'live\_%'
    and relname not like 'dry\_%'
$$;
revoke all on function data_version() from public;
do $$ begin
  grant execute on function data_version() to anon, authenticated;
exception when undefined_object then raise notice 'anon 롤 없음 — 건너뜀';
end $$;
