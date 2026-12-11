import os, psycopg2
c0=psycopg2.connect(os.environ["SUPABASE_DB_URL"]); c=c0.cursor()
c.execute("""
create table if not exists intraday_hourly (
  trade_date date not null,
  code text not null,
  hour smallint not null,            -- 봉 시작 시(9=09:00~10:00 … 19=19:00~20:00)
  open numeric, high numeric, low numeric, close numeric,
  volume bigint, amount numeric,     -- 거래대금은 분봉 거래량x종가 합(추정)
  src text,                          -- UN(통합) / J(KRX) / J+NX
  keep boolean not null default false,   -- true 면 5거래일 지나도 삭제하지 않음(보유·거래 종목)
  collected_at timestamptz not null default now(),
  primary key (trade_date, code, hour)
);
create index if not exists idx_intraday_hourly_code on intraday_hourly (code, trade_date desc);
alter table intraday_hourly enable row level security;
do $$ begin
  if not exists (select 1 from pg_policies where tablename='intraday_hourly' and policyname='intraday_hourly_read') then
    create policy intraday_hourly_read on intraday_hourly for select using (true);
  end if;
end $$;
grant select on intraday_hourly to anon, authenticated;
""")
c0.commit()
c.execute("select count(*) from intraday_hourly")
open("hourly_create.md","w").write("intraday_hourly 생성 완료, 행 수 %s"%c.fetchone()[0])
