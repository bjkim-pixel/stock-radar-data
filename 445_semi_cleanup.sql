-- 2026-12-23 bj: 반도체 추종 화면 축소에 따른 표 정리. 백업(stock-radar-backup-9) 확인 뒤 실행.
-- 유지: market_investor_detail(인버스 B 전략), market_events sidecar(타임라인·인버스 C 점검), kis_short_daily 의 삼성전자·SK하이닉스
drop table if exists public.krx_fut_daily, public.kis_credit_daily, public.semi_hold_daily;
delete from public._anon_lock_list where relname in ('krx_fut_daily','kis_credit_daily','semi_hold_daily');
create table public.kis_short_keep as select * from public.kis_short_daily where code in ('005930','000660');
truncate public.kis_short_daily;                    -- 파일 크기까지 바로 줄이려고 delete 대신 비우고 다시 넣음
insert into public.kis_short_daily select * from public.kis_short_keep;
drop table public.kis_short_keep;
