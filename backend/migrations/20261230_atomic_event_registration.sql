-- Run once in the Supabase SQL Editor. This serializes seat allocation per event,
-- so concurrent requests cannot overbook the existing registrations table.
alter table public.events
  add column if not exists description text,
  add column if not exists category text,
  add column if not exists event_date date,
  add column if not exists start_time time,
  add column if not exists end_time time,
  add column if not exists venue text,
  add column if not exists image_url text;

create or replace function public.register_for_event(p_event_id uuid, p_user_id uuid)
returns jsonb
language plpgsql
security invoker
set search_path = public
as $$
declare
  selected_event public.events%rowtype;
  current_count bigint;
  created_registration public.registrations%rowtype;
begin
  select * into selected_event
  from public.events
  where id = p_event_id
  for update;

  if not found then
    raise exception 'Event not found' using errcode = 'P0001';
  end if;
  if lower(coalesce(selected_event.status, 'open')) = 'closed' then
    raise exception 'Event registration is closed' using errcode = 'P0001';
  end if;
  if exists (select 1 from public.registrations where event_id = p_event_id and user_id = p_user_id) then
    raise exception 'User is already registered for this event' using errcode = '23505';
  end if;

  select count(*) into current_count
  from public.registrations where event_id = p_event_id;
  if selected_event.capacity is not null and current_count >= selected_event.capacity then
    raise exception 'Event is full' using errcode = 'P0001';
  end if;

  insert into public.registrations (event_id, user_id)
  values (p_event_id, p_user_id)
  returning * into created_registration;
  return to_jsonb(created_registration);
end;
$$;

grant execute on function public.register_for_event(uuid, uuid) to anon, authenticated;

create or replace function public.delete_event_and_registrations(p_event_id uuid)
returns boolean
language plpgsql
security invoker
set search_path = public
as $$
begin
  perform 1 from public.events where id = p_event_id for update;
  if not found then
    return false;
  end if;
  delete from public.registrations where event_id = p_event_id;
  delete from public.events where id = p_event_id;
  return true;
end;
$$;

grant execute on function public.delete_event_and_registrations(uuid) to anon, authenticated;

-- The Flask API intentionally has no authentication and uses Supabase's anon
-- key. These policies permit the public workflows implemented by that API.
grant select, insert, update, delete on public.events to anon, authenticated;
grant select, insert, delete on public.registrations to anon, authenticated;
grant select on public.users to anon, authenticated;

do $$
begin
  if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'events' and policyname = 'campusconnect_public_events') then
    execute 'create policy campusconnect_public_events on public.events for all to anon, authenticated using (true) with check (true)';
  end if;
  if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'registrations' and policyname = 'campusconnect_public_registrations') then
    execute 'create policy campusconnect_public_registrations on public.registrations for all to anon, authenticated using (true) with check (true)';
  end if;
  if not exists (select 1 from pg_policies where schemaname = 'public' and tablename = 'users' and policyname = 'campusconnect_public_user_lookup') then
    execute 'create policy campusconnect_public_user_lookup on public.users for select to anon, authenticated using (true)';
  end if;
end;
$$;

notify pgrst, 'reload schema';
