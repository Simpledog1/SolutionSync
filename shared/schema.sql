-- SolutionSync shared state for several devices (Supabase / PostgreSQL 15+).
--
-- Run this whole file once in the Supabase SQL editor (see docs/MULTI_DEVICE_SETUP.md). It is safe to
-- run again after an update: everything is "create if missing" or "create or replace".
--
-- Security model
--   * The tables live in the private schema "solsync", which the public API cannot reach.
--     Row Level Security is also on, with no policies, so direct table access is denied.
--   * Devices call only the public.solsync_* functions. Each call carries the device's own
--     secret token; only its SHA-256 hash is stored here. A revoked device gets nothing.
--   * Admin functions (create / revoke a device, release a stuck claim) are NOT callable
--     through the API; run them in the SQL editor, which only you can open.
--   * GitHub stays the source of truth for solution files. No solution code is stored here.

create schema if not exists solsync;
revoke all on schema solsync from public;

create table if not exists solsync.devices (
  id              uuid primary key default gen_random_uuid(),
  name            text not null check (length(btrim(name)) between 1 and 60),
  token_hash      bytea not null unique,
  created_at      timestamptz not null default now(),
  revoked_at      timestamptz,
  last_seen       timestamptz,
  last_run_at     timestamptz,
  last_run_status text,
  app_version     text
);

create table if not exists solsync.settings (
  id              int primary key default 1 check (id = 1),
  daily_limit     int not null default 4,
  max_daily_limit int not null default 20 check (max_daily_limit between 1 and 100),
  repos           jsonb not null default '{}'::jsonb,   -- platform -> remote_url, branch, language_dirs
  version         int not null default 1,               -- bumped on every change (optimistic locking)
  updated_at      timestamptz not null default now(),
  updated_by      uuid references solsync.devices(id),
  check (daily_limit between 0 and max_daily_limit)
);
insert into solsync.settings(id) values (1) on conflict do nothing;

-- One row per solution file. Quota rule (same as the local ledger): a row counts against its
-- Manila day while 'reserved', 'committed' or 'verified'; 'failed' rows free their slot.
create table if not exists solsync.uploads (
  id          bigserial primary key,
  batch_id    text not null,          -- one batch = one exercise (all its files)
  day         date not null,          -- Manila day the quota is charged to
  platform    text not null,          -- hackerrank | exercism | codeforces (checked below)
  item_key    text not null,          -- e.g. exercism:python/bob (platform + track/challenge)
  file_path   text not null,          -- path inside the solution repository
  sha256      text not null,
  commit_sha  text,
  status      text not null check (status in ('reserved', 'committed', 'verified', 'failed')),
  error       text,
  device_id   uuid not null references solsync.devices(id),
  lease_until timestamptz,            -- a 'reserved' claim expires after this
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  unique (batch_id, file_path)
);
-- Platform names: lowercase ids such as 'codeforces'. Earlier versions allowed only 'hackerrank'
-- and 'exercism'; re-running this file replaces that check, so new platforms need no new schema.
alter table solsync.uploads drop constraint if exists uploads_platform_check;
alter table solsync.uploads add constraint uploads_platform_check
  check (platform ~ '^[a-z][a-z0-9_]{1,30}$');
create index if not exists uploads_counting on solsync.uploads(day)
  where status in ('reserved', 'committed', 'verified');
-- Backstop: two active claims can never hold the same file of the same solution.
create unique index if not exists uploads_one_active_claim on solsync.uploads(item_key, file_path)
  where status in ('reserved', 'committed');
create index if not exists uploads_by_device on solsync.uploads(device_id, updated_at desc);

-- Only one device runs a live sync (and pushes to GitHub) at a time.
create table if not exists solsync.run_lease (
  id         int primary key default 1 check (id = 1),
  device_id  uuid references solsync.devices(id),
  run_id     text,
  expires_at timestamptz
);
insert into solsync.run_lease(id) values (1) on conflict do nothing;

alter table solsync.devices   enable row level security;
alter table solsync.settings  enable row level security;
alter table solsync.uploads   enable row level security;
alter table solsync.run_lease enable row level security;

-- ------------------------------------------------------------------ internal helpers
create or replace function solsync.today() returns date
language sql stable set search_path = '' as $$
  select (now() at time zone 'Asia/Manila')::date
$$;

create or replace function solsync.device(p_token text) returns solsync.devices
language plpgsql set search_path = '' as $$
declare d solsync.devices;
begin
  update solsync.devices set last_seen = now()
   where token_hash = sha256(convert_to(coalesce(p_token, ''), 'UTF8')) and revoked_at is null
  returning * into d;
  if d.id is null then
    raise exception 'device not authorized' using errcode = '28000';
  end if;
  return d;
end $$;

create or replace function solsync.used_on(p_day date) returns int
language sql stable set search_path = '' as $$
  select count(*)::int from solsync.uploads
   where day = p_day and status in ('reserved', 'committed', 'verified')
$$;

-- A 'reserved' claim whose lease ran out belongs to a run that died: free its slot.
create or replace function solsync.expire_claims() returns void
language sql set search_path = '' as $$
  update solsync.uploads set status = 'failed', error = 'claim expired', updated_at = now()
   where status = 'reserved' and lease_until < now()
$$;

create or replace function solsync.settings_json() returns jsonb
language sql stable set search_path = '' as $$
  select jsonb_build_object('daily_limit', daily_limit, 'max_daily_limit', max_daily_limit,
                            'repos', repos, 'version', version, 'updated_at', updated_at,
                            'updated_by', (select name from solsync.devices where id = s.updated_by))
    from solsync.settings s where id = 1
$$;

create or replace function solsync.batches_json(p_where_device uuid, p_open_only boolean) returns jsonb
language sql stable set search_path = '' as $$
  select coalesce(jsonb_agg(b order by b->>'created_at'), '[]'::jsonb) from (
    select jsonb_build_object(
             'batch_id', batch_id, 'day', min(day), 'platform', min(platform),
             'item_key', min(item_key), 'status', min(status), 'commit_sha', min(commit_sha),
             'error', min(error), 'created_at', min(created_at),
             'files', jsonb_agg(jsonb_build_array(file_path, sha256) order by id)) as b
      from solsync.uploads
     where device_id = p_where_device
       and (not p_open_only or status in ('reserved', 'committed')
            or (status = 'failed' and error = 'claim expired'))
     group by batch_id) x
$$;

-- ------------------------------------------------------------------ device API
-- Every function below checks the device token first. Errors are raised, never hidden.

create or replace function public.solsync_hello(p_token text, p_version text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare d solsync.devices;
begin
  d := solsync.device(p_token);
  update solsync.devices set app_version = coalesce(nullif(left(p_version, 40), ''), app_version) where id = d.id;
  return jsonb_build_object(
    'device', jsonb_build_object('id', d.id, 'name', d.name),
    'day', solsync.today(), 'server_time', now(),
    'settings', solsync.settings_json(),
    'used_today', solsync.used_on(solsync.today()));
end $$;

create or replace function public.solsync_state(p_token text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare d solsync.devices; v_day date := solsync.today();
begin
  d := solsync.device(p_token);
  perform solsync.expire_claims();
  return jsonb_build_object(
    'device', jsonb_build_object('id', d.id, 'name', d.name),
    'day', v_day, 'server_time', now(),
    'settings', solsync.settings_json(),
    'used_today', solsync.used_on(v_day),
    'verified_today', (select count(*) from solsync.uploads where day = v_day and status = 'verified'),
    'today_uploads', (select coalesce(jsonb_agg(jsonb_build_object(
         'ts', u.updated_at, 'platform', u.platform, 'item_key', u.item_key,
         'file_path', u.file_path, 'device', dv.name) order by u.updated_at), '[]'::jsonb)
       from solsync.uploads u join solsync.devices dv on dv.id = u.device_id
      where u.day = v_day and u.status = 'verified'),
    'history', (select coalesce(jsonb_object_agg(day, n), '{}'::jsonb) from (
       select day, count(*) as n from solsync.uploads
        where status = 'verified' and day > v_day - 30 group by day) h),
    'devices', (select coalesce(jsonb_agg(jsonb_build_object(
         'id', dv.id, 'name', dv.name, 'me', dv.id = d.id, 'last_seen', dv.last_seen,
         'last_run_at', dv.last_run_at, 'last_run_status', dv.last_run_status,
         'app_version', dv.app_version, 'created_at', dv.created_at,
         'uploads_total', (select count(*) from solsync.uploads u where u.device_id = dv.id and u.status = 'verified'),
         'last_upload', (select max(updated_at) from solsync.uploads u where u.device_id = dv.id and u.status = 'verified'))
         order by dv.created_at), '[]'::jsonb)
       from solsync.devices dv where dv.revoked_at is null),
    'run', (select case when l.expires_at > now() then jsonb_build_object(
         'device', (select name from solsync.devices where id = l.device_id),
         'me', l.device_id = d.id, 'until', l.expires_at) end
       from solsync.run_lease l where id = 1),
    'claims', (select coalesce(jsonb_agg(distinct jsonb_build_object(
         'item_key', u.item_key, 'status', u.status, 'device', dv.name, 'me', u.device_id = d.id)), '[]'::jsonb)
       from solsync.uploads u join solsync.devices dv on dv.id = u.device_id
      where u.status in ('reserved', 'committed')),
    'recent', (select coalesce(jsonb_agg(r order by r->>'ts' desc), '[]'::jsonb) from (
       select jsonb_build_object('ts', max(u.updated_at), 'item_key', u.item_key, 'platform', min(u.platform),
                                 'device', min(dv.name), 'files', count(*)) as r
         from solsync.uploads u join solsync.devices dv on dv.id = u.device_id
        where u.status = 'verified' group by u.batch_id, u.item_key
        order by max(u.updated_at) desc limit 10) x));
end $$;

-- Take the one live-sync lease. Free, expired, or already ours = granted.
create or replace function public.solsync_acquire_run(p_token text, p_run_id text, p_minutes int)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare d solsync.devices; l solsync.run_lease;
begin
  d := solsync.device(p_token);
  select * into l from solsync.run_lease where id = 1 for update;
  if l.device_id is not null and l.expires_at > now() and l.device_id <> d.id then
    return jsonb_build_object('ok', false, 'device', (select name from solsync.devices where id = l.device_id),
                              'until', l.expires_at);
  end if;
  update solsync.run_lease
     set device_id = d.id, run_id = p_run_id,
         expires_at = now() + make_interval(mins => least(greatest(coalesce(p_minutes, 90), 1), 180))
   where id = 1 returning * into l;
  return jsonb_build_object('ok', true, 'until', l.expires_at);
end $$;

create or replace function public.solsync_release_run(p_token text, p_run_id text, p_status text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare d solsync.devices;
begin
  d := solsync.device(p_token);
  update solsync.devices set last_run_at = now(), last_run_status = left(p_status, 60) where id = d.id;
  update solsync.run_lease set device_id = null, run_id = null, expires_at = null
   where id = 1 and device_id = d.id and run_id = p_run_id;
  return jsonb_build_object('ok', true);
end $$;

-- Atomically claim one exercise and reserve quota for all its files.
-- The batch id comes from the device, so repeating a call after a lost reply is harmless.
create or replace function public.solsync_reserve(p_token text, p_run_id text, p_batch_id text,
                                                  p_platform text, p_item_key text, p_files jsonb)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  d solsync.devices; l solsync.run_lease; s solsync.settings;
  v_day date := solsync.today(); v_n int := coalesce(jsonb_array_length(p_files), 0);
  v_other record;
begin
  d := solsync.device(p_token);
  perform pg_advisory_xact_lock(hashtext('solsync.reserve'));   -- one reservation at a time, everywhere
  if exists (select 1 from solsync.uploads where batch_id = p_batch_id and device_id = d.id) then
    return jsonb_build_object('ok', true, 'batch_id', p_batch_id, 'day', v_day, 'repeat', true);
  end if;
  select * into l from solsync.run_lease where id = 1;
  if l.device_id is distinct from d.id or l.run_id is distinct from p_run_id or l.expires_at <= now() then
    return jsonb_build_object('ok', false, 'reason', 'no_lease');
  end if;
  perform solsync.expire_claims();
  select u.status, dv.name into v_other from solsync.uploads u join solsync.devices dv on dv.id = u.device_id
   where u.item_key = p_item_key and u.status in ('reserved', 'committed') limit 1;
  if found then
    return jsonb_build_object('ok', false, 'reason', 'claimed', 'device', v_other.name, 'status', v_other.status);
  end if;
  select * into s from solsync.settings where id = 1;
  if v_n < 1 or solsync.used_on(v_day) + v_n > s.daily_limit then
    return jsonb_build_object('ok', false, 'reason', 'quota', 'used', solsync.used_on(v_day),
                              'limit', s.daily_limit, 'day', v_day);
  end if;
  insert into solsync.uploads(batch_id, day, platform, item_key, file_path, sha256, status, device_id, lease_until)
  select p_batch_id, v_day, p_platform, p_item_key, f->>0, f->>1, 'reserved', d.id, l.expires_at
    from jsonb_array_elements(p_files) f;
  return jsonb_build_object('ok', true, 'batch_id', p_batch_id, 'day', v_day);
end $$;

-- Move one of our batches along: reserved -> committed -> verified, or -> failed.
create or replace function public.solsync_update_batch(p_token text, p_batch_id text, p_status text,
                                                       p_commit_sha text, p_error text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare d solsync.devices; v_cur text; v_err text;
begin
  d := solsync.device(p_token);
  select min(status), min(error) into v_cur, v_err from solsync.uploads
   where batch_id = p_batch_id and device_id = d.id;
  if v_cur is null then
    raise exception 'unknown batch %', p_batch_id using errcode = 'P0002';
  end if;
  if p_status not in ('committed', 'verified', 'failed') then
    raise exception 'invalid status %', p_status using errcode = '22023';
  end if;
  if v_cur = 'verified' then        -- final: repeating "verified" is fine, anything else is refused
    return jsonb_build_object('ok', p_status = 'verified', 'status', v_cur);
  end if;
  if v_cur = 'failed' and p_status <> 'failed' then
    if v_err = 'claim expired' and p_status = 'verified' then
      null;                         -- it reached GitHub after all: record the truth
    else
      return jsonb_build_object('ok', false, 'status', v_cur, 'reason', coalesce(v_err, 'failed'));
    end if;
  end if;
  update solsync.uploads
     set status = p_status, commit_sha = coalesce(p_commit_sha, commit_sha), error = p_error,
         lease_until = case when p_status = 'reserved' then lease_until end, updated_at = now()
   where batch_id = p_batch_id and device_id = d.id;
  return jsonb_build_object('ok', true, 'status', p_status);
end $$;

-- A committed batch pushed on a later day is charged to today's quota (if it fits).
create or replace function public.solsync_move_batch(p_token text, p_batch_id text)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare d solsync.devices; v_day date := solsync.today(); v_n int; v_old date; s solsync.settings;
begin
  d := solsync.device(p_token);
  perform pg_advisory_xact_lock(hashtext('solsync.reserve'));
  select count(*), min(day) into v_n, v_old from solsync.uploads
   where batch_id = p_batch_id and device_id = d.id and status in ('reserved', 'committed');
  if v_n = 0 then
    return jsonb_build_object('ok', false, 'reason', 'not open');
  end if;
  if v_old = v_day then
    return jsonb_build_object('ok', true, 'day', v_day);
  end if;
  select * into s from solsync.settings where id = 1;
  if solsync.used_on(v_day) + v_n > s.daily_limit then
    return jsonb_build_object('ok', false, 'reason', 'quota');
  end if;
  update solsync.uploads set day = v_day, updated_at = now() where batch_id = p_batch_id and device_id = d.id;
  return jsonb_build_object('ok', true, 'day', v_day);
end $$;

create or replace function public.solsync_open_batches(p_token text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare d solsync.devices;
begin
  d := solsync.device(p_token);
  return solsync.batches_json(d.id, true);
end $$;

-- Change the shared daily limit. p_version must be the version the device last saw, so two
-- devices saving at once cannot silently overwrite each other.
create or replace function public.solsync_set_limit(p_token text, p_limit int, p_version int)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare d solsync.devices; s solsync.settings;
begin
  d := solsync.device(p_token);
  select * into s from solsync.settings where id = 1 for update;
  if p_version is distinct from s.version then
    return jsonb_build_object('ok', false, 'reason', 'conflict', 'settings', solsync.settings_json());
  end if;
  if p_limit is null or p_limit < 0 or p_limit > s.max_daily_limit then
    raise exception 'daily limit must be a whole number from 0 to %', s.max_daily_limit using errcode = '22023';
  end if;
  update solsync.settings set daily_limit = p_limit, version = version + 1, updated_at = now(), updated_by = d.id
   where id = 1;
  return jsonb_build_object('ok', true, 'settings', solsync.settings_json());
end $$;

create or replace function public.solsync_rename(p_token text, p_name text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare d solsync.devices;
begin
  d := solsync.device(p_token);
  if length(btrim(coalesce(p_name, ''))) not between 1 and 60 then
    raise exception 'device name must be 1 to 60 characters' using errcode = '22023';
  end if;
  update solsync.devices set name = btrim(p_name) where id = d.id;
  return jsonb_build_object('ok', true, 'name', btrim(p_name));
end $$;

-- One-time migration of a device's local history. Re-running it inserts nothing twice.
-- Shared settings are only seeded while they are still untouched (version 1).
create or replace function public.solsync_import(p_token text, p_rows jsonb, p_daily_limit int,
                                                 p_max_daily_limit int, p_repos jsonb)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare d solsync.devices; v_new int; s solsync.settings;
begin
  d := solsync.device(p_token);
  perform pg_advisory_xact_lock(hashtext('solsync.reserve'));
  insert into solsync.uploads(batch_id, day, platform, item_key, file_path, sha256, commit_sha, status,
                              error, device_id, created_at, updated_at)
  select r->>'batch_id', (r->>'day')::date, r->>'platform', r->>'item_key', r->>'file_path', r->>'sha256',
         r->>'commit_sha', r->>'status', r->>'error', d.id,
         coalesce((r->>'created_at')::timestamptz, now()), coalesce((r->>'updated_at')::timestamptz, now())
    from jsonb_array_elements(p_rows) r
  on conflict do nothing;
  get diagnostics v_new = row_count;
  select * into s from solsync.settings where id = 1 for update;
  if s.version = 1 then
    update solsync.settings
       set max_daily_limit = coalesce(p_max_daily_limit, max_daily_limit),
           daily_limit = coalesce(p_daily_limit, daily_limit),
           repos = case when repos = '{}'::jsonb then coalesce(p_repos, repos) else repos end,
           version = version + 1, updated_at = now(), updated_by = d.id
     where id = 1;
  elsif s.repos = '{}'::jsonb and p_repos is not null then
    update solsync.settings set repos = p_repos, version = version + 1, updated_at = now(), updated_by = d.id
     where id = 1;
  end if;
  return jsonb_build_object('ok', true, 'inserted', v_new,
    'totals', (select coalesce(jsonb_object_agg(status, n), '{}'::jsonb)
                 from (select status, count(*) n from solsync.uploads where device_id = d.id group by status) t),
    'settings', solsync.settings_json());
end $$;

-- ------------------------------------------------------------------ admin (SQL editor only)
-- Creates a device and returns its token ONCE. Store it on that device (docs/MULTI_DEVICE_SETUP.md).
create or replace function public.solsync_admin_create_device(p_name text) returns text
language plpgsql security definer set search_path = '' as $$
declare v_token text := replace(gen_random_uuid()::text, '-', '') || replace(gen_random_uuid()::text, '-', '');
begin
  insert into solsync.devices(name, token_hash) values (btrim(p_name), sha256(convert_to(v_token, 'UTF8')));
  return v_token;
end $$;

-- Revoking keeps the device's upload history; it only stops the token from working.
create or replace function public.solsync_admin_revoke_device(p_name text) returns text
language plpgsql security definer set search_path = '' as $$
declare v_n int;
begin
  update solsync.devices set revoked_at = now() where name = btrim(p_name) and revoked_at is null;
  get diagnostics v_n = row_count;
  update solsync.run_lease set device_id = null, run_id = null, expires_at = null
   where device_id in (select id from solsync.devices where revoked_at is not null);
  return v_n || ' device(s) revoked';
end $$;

-- For a claim stuck on a device that will never come back (a committed upload that was
-- never pushed). Check GitHub first: if the file is there, keep it ('verified').
create or replace function public.solsync_admin_release_claim(p_item_key text, p_status text)
returns text language plpgsql security definer set search_path = '' as $$
declare v_n int;
begin
  if p_status not in ('failed', 'verified') then
    raise exception 'status must be failed or verified';
  end if;
  update solsync.uploads set status = p_status, error = 'released by admin', updated_at = now()
   where item_key = p_item_key and status in ('reserved', 'committed');
  get diagnostics v_n = row_count;
  return v_n || ' file row(s) released';
end $$;

-- ------------------------------------------------------------------ permissions
revoke all on all functions in schema solsync from public;
do $$
declare f record;
begin
  for f in select p.oid::regprocedure as sig, p.proname from pg_proc p
             join pg_namespace n on n.oid = p.pronamespace
            where n.nspname = 'public' and p.proname like 'solsync\_%' loop
    execute format('revoke all on function %s from public', f.sig);
    if exists (select 1 from pg_roles where rolname = 'anon') then
      execute format('revoke all on function %s from anon, authenticated', f.sig);
      if f.proname not like 'solsync\_admin\_%' then   -- admin functions: SQL editor only
        execute format('grant execute on function %s to anon, authenticated', f.sig);
      end if;
    end if;
  end loop;
end $$;
