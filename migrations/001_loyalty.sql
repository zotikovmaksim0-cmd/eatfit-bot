-- Run as postgres once. No customer-facing role can access these objects.
begin;
create table if not exists public.eatfit_loyalty_state (
 id integer primary key check (id=1), revision bigint not null default 0,
 profiles jsonb not null default '{}'::jsonb,
 updated_at timestamptz not null default now()
);
insert into public.eatfit_loyalty_state(id) values(1) on conflict do nothing;
create table if not exists public.eatfit_welcome_registry (
 account_id uuid primary key,
 email text not null unique,
 phone text unique,
 recorded_at timestamptz not null default now(),
 reason text not null
);
alter table public.eatfit_loyalty_state enable row level security;
alter table public.eatfit_welcome_registry enable row level security;
revoke all on public.eatfit_loyalty_state, public.eatfit_welcome_registry from public, anon, authenticated;
-- Existing auth accounts must never receive a second welcome after lost local files.
insert into public.eatfit_welcome_registry(account_id,email,reason)
select id, lower(email), 'pre_migration_account' from auth.users where email is not null
on conflict do nothing;

create or replace function public.eatfit_loyalty_load() returns jsonb
language sql security definer set search_path=public,pg_temp as $$
 select jsonb_build_object('revision',revision,'profiles',profiles)
 from public.eatfit_loyalty_state where id=1;
$$;

create or replace function public.eatfit_loyalty_save(expected_revision bigint, profiles jsonb)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare v_revision bigint;
begin
 if jsonb_typeof(profiles) <> 'object' then raise exception 'invalid_profiles'; end if;
 update public.eatfit_loyalty_state s set profiles=eatfit_loyalty_save.profiles,
 revision=s.revision+1,updated_at=now() where id=1 and revision=expected_revision
 returning revision into v_revision;
 if not found then raise exception 'loyalty_write_conflict'; end if;
 return jsonb_build_object('revision',v_revision);
end;
$$;

create or replace function public.eatfit_loyalty_register(account_id uuid, account_email text, profile jsonb)
returns jsonb language plpgsql security definer set search_path=public,pg_temp as $$
declare s public.eatfit_loyalty_state%rowtype; existing jsonb; existing_phone text;
 p text:=profile->>'phone'; e text:=lower(trim(account_email)); u jsonb;
 claimed uuid; granted boolean:=false; expires text;
begin
 if p !~ '^84[35789][0-9]{8}$' or p is null or e='' then raise exception 'invalid_profile'; end if;
 if not exists(select 1 from auth.users a where a.id=account_id and lower(a.email)=e)
 then raise exception 'invalid_account'; end if;
 select * into s from public.eatfit_loyalty_state where id=1 for update;
 select key,value into existing_phone,existing from jsonb_each(s.profiles)
 where value->>'auth_user_id'=account_id::text or lower(value->>'email')=e limit 1;
 if existing is not null then
  return jsonb_build_object('is_new',false,'user',existing,'phone',existing_phone,'revision',s.revision);
 end if;
 u:=s.profiles->p;
 if u is not null and coalesce(u->>'auth_user_id','') not in ('',account_id::text)
 then raise exception 'phone_already_registered'; end if;
 if u is not null and (lower(coalesce(u->>'name',''))<>lower(profile->>'name')
 or lower(coalesce(u->>'surname',''))<>lower(profile->>'surname'))
 then raise exception 'profile_mismatch'; end if;
 -- Unique account/email/phone reservation and profile creation are one transaction.
 insert into public.eatfit_welcome_registry as r(account_id,email,phone,reason)
 values(account_id,e,p,'welcome_granted') on conflict do nothing returning r.account_id into claimed;
 granted:=claimed is not null and u is null;
 if exists(select 1 from public.eatfit_welcome_registry r where r.phone=p
 and r.account_id<>eatfit_loyalty_register.account_id) then raise exception 'phone_already_registered'; end if;
 update public.eatfit_welcome_registry r set phone=p where r.account_id=eatfit_loyalty_register.account_id
 and r.phone is null;
 expires:=to_char((now() at time zone 'UTC')+interval '7 days','YYYY-MM-DD"T"HH24:MI:SS.US');
 u:=coalesce(u,jsonb_build_object('bonus_balance',0,'bonus_entries','[]'::jsonb,
 'xp',0,'coins',0,'streak_days',0,'orders_count',0,'total_spent',0,'created_at',now()));
 u:=u||jsonb_build_object('name',profile->>'name','surname',profile->>'surname',
 'phone',p,'email',e,'auth_user_id',account_id,'welcome_bonus_granted',true,'updated_at',now());
 if granted then
  u:=u||jsonb_build_object('bonus_balance',30000,'bonus_entries',jsonb_build_array(
  jsonb_build_object('amount',30000,'source','welcome','expires_at',expires)));
 end if;
 s.profiles:=jsonb_set(s.profiles,array[p],u,true);
 update public.eatfit_loyalty_state set profiles=s.profiles,revision=revision+1,updated_at=now()
 where id=1 returning revision into s.revision;
 return jsonb_build_object('is_new',granted,'user',u,'phone',p,'revision',s.revision);
end;
$$;
revoke all on function public.eatfit_loyalty_load() from public,anon,authenticated;
revoke all on function public.eatfit_loyalty_save(bigint,jsonb) from public,anon,authenticated;
revoke all on function public.eatfit_loyalty_register(uuid,text,jsonb) from public,anon,authenticated;
grant execute on function public.eatfit_loyalty_load() to service_role;
grant execute on function public.eatfit_loyalty_save(bigint,jsonb) to service_role;
grant execute on function public.eatfit_loyalty_register(uuid,text,jsonb) to service_role;
commit;
