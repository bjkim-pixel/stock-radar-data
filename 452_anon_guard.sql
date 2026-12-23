-- 비로그인(anon) 읽기 자동 잠금(2026-12-23, bj 승인)
--  161 로 잠근 뒤에도 수집 프로그램의 표 설정(grant select … to anon)이 다시 돌면 잠금이 풀려 60개가 공개돼 있었음 → 10분마다 다시 확인해 잠근다.
--  · anon 의 표·뷰·함수 권한을 거두고, 누구나 읽기(using true) 정책만 있는 표에는 주인만(owner_only·read_owner) 정책을 더함
--  · authenticated·service_role 이 쓰던 권한은 그대로. 바뀔 것이 없으면 아무것도 하지 않음. 되돌리기: cron.unschedule('anon_guard') 뒤 161_unlock_data.sql
create or replace function public.anon_guard() returns text language plpgsql set search_path = public, pg_catalog as $$
declare r record; n int := 0; p int := 0; f int := 0; bad text := '';
begin
  perform set_config('lock_timeout', '3s', true);
  for r in select c.oid, c.relname, c.relkind from pg_class c where c.relnamespace = 'public'::regnamespace and c.relkind in ('r','p','v','m')
             and (has_table_privilege('anon', c.oid, 'SELECT') or has_table_privilege('anon', c.oid, 'INSERT') or has_table_privilege('anon', c.oid, 'UPDATE') or has_table_privilege('anon', c.oid, 'DELETE'))
             and not exists (select 1 from pg_depend d where d.objid = c.oid and d.deptype = 'e') loop
    begin
      insert into _anon_lock_list values (r.relname, r.relkind) on conflict (relname) do nothing;
      execute format('revoke all on public.%I from anon, public', r.relname); n := n + 1;
    exception when others then bad := bad || r.relname || ' '; end;
  end loop;
  for r in select distinct t.tablename from pg_policies t where t.schemaname = 'public' and t.qual = 'true' and t.cmd in ('SELECT','ALL') and t.permissive = 'PERMISSIVE' and t.roles && array['public','authenticated']::name[]
             and not exists (select 1 from pg_policies o where o.schemaname = 'public' and o.tablename = t.tablename and o.policyname = 'owner_only') loop
    begin
      execute format('create policy owner_only on public.%I as restrictive for select to authenticated using ((select public.is_owner()))', r.tablename); p := p + 1;
    exception when others then bad := bad || r.tablename || '(정책) '; end;
  end loop;
  for r in select pr.oid, pr.oid::regprocedure::text sig, has_function_privilege('authenticated', pr.oid, 'EXECUTE') au, has_function_privilege('service_role', pr.oid, 'EXECUTE') sv from pg_proc pr
             where pr.pronamespace = 'public'::regnamespace and has_function_privilege('anon', pr.oid, 'EXECUTE') and not exists (select 1 from pg_depend d where d.objid = pr.oid and d.deptype = 'e') loop
    begin
      if r.au then execute format('grant execute on function %s to authenticated', r.sig); end if;
      if r.sv then execute format('grant execute on function %s to service_role', r.sig); end if;
      execute format('revoke execute on function %s from anon, public', r.sig); f := f + 1;
    exception when others then bad := bad || r.sig || ' '; end;
  end loop;
  return format('표·뷰 %s · 정책 %s · 함수 %s%s', n, p, f, case when bad = '' then '' else ' · 실패: ' || bad end);
end $$;
revoke all on function public.anon_guard() from public, anon, authenticated;
-- 만든 사람 권한으로 읽히던 뷰 5개 → 읽는 사람 권한으로
alter view public.v_wt_record set (security_invoker = on);
alter view public.v_flow_record set (security_invoker = on);
alter view public.v_kiwoom_accounts set (security_invoker = on);
alter view public.v_market_warn_latest set (security_invoker = on);
alter view public.v_f13_change set (security_invoker = on);
select public.anon_guard();
select cron.schedule('anon_guard', '3-59/10 * * * *', 'select public.anon_guard()');
