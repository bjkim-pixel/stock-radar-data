-- 전략 검증실(2026-12-23 bj 승인): 원본과 개선판을 주문 없이 같은 가격·비용으로 기록
-- · lab_trades : 규칙마다 걸린 종목 1건 = 1행. 한번 기록한 매수는 바꾸지 않고, 끝나지 않은 거래의 매도 결과만 갱신(끝나면 고정)
--                src 'past' = 만들 때 소급 계산(2025-12~), 'live' = 그 뒤 매일 기록. 화면은 읽지 않음(정책 없음)
-- · lab_board  : 화면·텔레그램용 요약 1행(로그인한 주인만 읽음)
create table if not exists public.lab_trades (
  v text not null, d date not null, code text not null, name text, sector text, sec_rk int, cap_eok int,
  px numeric not null, status text not null default 'open', xd date, xpx numeric, pct numeric, mkt numeric, mfe numeric, why text,
  src text not null, updated_at timestamptz not null default now(), primary key (v, d, code)
);
create index if not exists lab_trades_open_idx on public.lab_trades (v) where status = 'open';
alter table public.lab_trades enable row level security;
revoke all on public.lab_trades from anon, authenticated;
create table if not exists public.lab_board (id int primary key, d date, payload jsonb not null, updated_at timestamptz not null default now());
alter table public.lab_board enable row level security;
revoke all on public.lab_board from anon, authenticated;
grant select on public.lab_board to authenticated;
drop policy if exists "read_owner" on public.lab_board;
create policy "read_owner" on public.lab_board for select to authenticated using ((select public.is_owner()));
