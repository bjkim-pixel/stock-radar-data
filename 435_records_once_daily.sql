-- 2026-12-20 bj 승인: 준비 신호·무게수(G 규칙) 기록을 하루 1번(20:40·20:50)만 실행 — Supabase 전송량 절감.
-- 두 기록은 매번 처음부터 전체를 다시 계산하므로 18시대 회차를 빼도 빠지는 날은 없음(화면 갱신만 저녁 한 번).
-- 되돌리기: 432_gh_dispatch.sql 의 주석 처리된 두 줄을 다시 cron.schedule 로 실행.
select cron.unschedule(jobname) from cron.job where jobname in ('ghd_g_shadow_1', 'ghd_prep_signal_1');
