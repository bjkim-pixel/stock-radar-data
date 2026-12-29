-- 458: 종목상세 상단 기업개요(네이버증권 WISEreport 3줄 요약) 캐시 테이블 — Supabase SQL Editor에서 1회 실행 (2026-12-29)
--
-- 목적: 종목상세 화면이 매번 외부(WISEreport)를 부르지 않도록, 458_stock_overview_collect.py 가
--       긁어 둔 기업개요 3줄 요약을 저장해 두는 자리. 프론트는 이 표를 REST(anon key + 로그인 토큰)로 읽는다.
-- 설계: v_stock_summary · stocks 같은 기존 대형 표/뷰는 건드리지 않는 독립 표 하나.
--       (기존 뷰를 붙이면 캐시된 뷰 무효화·재계산 사이드이펙트가 생기므로 원천 차단)
-- 컬럼:
--   code           종목코드(6자리, stocks.code 와 같은 값)
--   summary_lines  요약 문장 배열(jsonb). 보통 3줄. WISEreport 에 요약이 없는 종목(ETF·스팩 등)은 행을 만들지 않는다
--   summary_text   검색·미리보기용으로 합친 텍스트
--   source         수집처 (기본 'wisereport')
--   updated_at     마지막 수집 시각
-- 권한: 452_anon_guard.sql 과 같은 규칙 — anon 은 전부 회수, authenticated 는 주인(is_owner)만 select.
--       자동 잠금 목록(_anon_lock_list)에도 올려 둔다(452 anon_guard 가 10분마다 다시 확인).
-- 재실행해도 안전(if not exists / drop policy if exists …). 되돌리기:
--   delete from public._anon_lock_list where relname = 'stock_overview'; drop table public.stock_overview;

create table if not exists public.stock_overview (
  code text primary key,
  summary_lines jsonb not null default '[]'::jsonb,
  summary_text text not null default '',
  source text not null default 'wisereport',
  updated_at timestamptz not null default now()
);

comment on table public.stock_overview is '종목상세 상단 기업개요 3줄 요약 캐시(WISEreport). 458_stock_overview_collect.py 가 채운다';
comment on column public.stock_overview.summary_lines is '기업개요 요약 문장 배열(보통 3줄). 비어 있으면 화면에서 카드를 숨긴다';
comment on column public.stock_overview.summary_text is '요약 문장을 공백으로 합친 텍스트(검색·미리보기용)';

alter table public.stock_overview enable row level security;

drop policy if exists "public read" on public.stock_overview;
do $$
begin
  if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'stock_overview' and policyname = 'read_owner') then
    create policy read_owner on public.stock_overview for select to authenticated using ((select public.is_owner()));
  end if;
end $$;

revoke all on public.stock_overview from anon, authenticated, public;
grant select on public.stock_overview to authenticated;

-- 452 anon_guard 가 revoke 할 목록에 미리 올려 둔다(이미 있으면 그대로)
insert into public._anon_lock_list values ('stock_overview', 'r') on conflict (relname) do nothing;
