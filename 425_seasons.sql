-- 시장 사계(우라가미)·코스톨라니 달걀 판정용 수집 표 — 2026-12-14 bj 승인(1단계: 수집 표와 과거 채우기)
-- 425_seasons_collect.py 가 apply 모드에서 이 파일을 먼저 실행합니다(여러 번 실행해도 안전). 모든 표는 주인만 읽기.
-- 단위: 금리 %, 금액 억원(수출만 백만 달러), 날짜는 KST.

-- 1) 주간 금리: 국고채 10년(주 마지막 거래일 종가)과 그 주 금요일 기준 기준금리
create table if not exists public.season_rate_weekly (
  week       date primary key,          -- 그 주 월요일
  kr10       numeric,                   -- 국고채 10년(%)
  kr10_src   text,                      -- naver(일별 종가) | fred(월평균을 그 달 모든 주에 같게)
  base_rate  numeric,                   -- 한국은행 기준금리(%), 2008-03 이전은 콜금리 목표
  updated_at timestamptz default now()
);

-- 2) 기준금리 결정 이력(한국은행 발표일 기준)
create table if not exists public.season_base_rate (
  eff_date   date primary key,
  rate       numeric not null,
  src        text,                      -- seed(코드에 넣은 목록) | bok(한국은행 페이지)
  updated_at timestamptz default now()
);

-- 3) 월간 거시 지표: 지금은 수출(EXP, 백만 달러, 계절조정). 같은 표에 항목을 늘릴 수 있게 item 열을 둠
create table if not exists public.season_macro_monthly (
  month      date not null,             -- 그 달 1일
  item       text not null,             -- EXP
  value      numeric,
  src        text,                      -- fred
  updated_at timestamptz default now(),
  primary key (month, item)
);

-- 4) 분기 상장사 영업이익 합계(DART 주요계정, 연결 우선·없으면 별도, 지주회사 제외, 회사 단위라 우선주 중복 없음)
create table if not exists public.season_earnings_q (
  q            text primary key,        -- 2024Q3
  q_end        date,
  op_all       numeric,                 -- 영업이익 합계(억원)
  op_ex_semi   numeric,                 -- 삼성전자·SK하이닉스 뺀 합계(억원)
  yoy_all      numeric,                 -- 같은 회사끼리 1년 전 같은 분기 대비(%)
  yoy_ex_semi  numeric,
  n_corps      int,                     -- 합계에 든 회사 수
  n_matched    int,                     -- 전년 동분기와 짝지어 비교한 회사 수
  updated_at   timestamptz default now()
);

-- 5) 일별 시장 돈 흐름: 거래대금(코스피·코스닥 지수 기준), 고객예탁금, 신용융자 잔고
create table if not exists public.season_money_daily (
  d           date primary key,
  kospi_amt   numeric,                  -- 억원
  kosdaq_amt  numeric,                  -- 억원
  deposit     numeric,                  -- 고객예탁금(억원)
  credit      numeric,                  -- 신용융자 잔고(억원)
  updated_at  timestamptz default now()
);

-- 6) 주간 판정 기록(2단계에서 채움): 국면·확정 여부·확신도·달걀 위치·체크리스트
create table if not exists public.season_log (
  week        date primary key,         -- 판정한 주의 월요일
  phase       text,                     -- 금융 | 실적 | 역금융 | 역실적
  confirmed   boolean,                  -- 2번 연속이면 true
  confidence  numeric,                  -- 0~1
  egg_orig    text,                     -- A1~B3
  egg_rate    text,                     -- A~F
  inputs      jsonb,                    -- 판정에 쓴 값(코스피·5개월선·수출 YoY·금리 등)과 기준 시점
  checklist   jsonb,                    -- 확인 항목별 충족 여부
  updated_at  timestamptz default now()
);

do $$
declare t text;
begin
  foreach t in array array['season_rate_weekly','season_base_rate','season_macro_monthly','season_earnings_q','season_money_daily','season_log'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on public.%I from anon', t);
    execute format('grant select on public.%I to authenticated', t);
    execute format('drop policy if exists "read_owner" on public.%I', t);
    execute format('create policy "read_owner" on public.%I for select to authenticated using ((select public.is_owner()))', t);
    execute format('drop policy if exists "owner_only" on public.%I', t);
    execute format('create policy "owner_only" on public.%I as restrictive for select to authenticated using ((select public.is_owner()))', t);
  end loop;
end $$;
