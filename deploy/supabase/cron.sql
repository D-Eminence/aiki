-- Runs Aiki's scheduler every 30 seconds by calling the Vercel deployment.
-- Routines, plan expiry and clean-up all happen in that call. Without it, routines never run on Vercel.
--
-- Run this once in Supabase: Dashboard > SQL Editor > New query. Replace the two values marked CHANGE ME first:
--   1. your public address (the same as BASE_URL), and
--   2. the same random string you set as CRON_SECRET in Vercel.
-- It is safe to run again: it replaces the old job and secret.

create extension if not exists pg_cron;
create extension if not exists pg_net;

-- Keep the secret in Supabase Vault, not in the job's text.
do $$
begin
  if exists (select 1 from vault.secrets where name = 'aiki_cron_secret') then
    perform vault.update_secret((select id from vault.secrets where name = 'aiki_cron_secret'), 'CHANGE ME: your CRON_SECRET');
  else
    perform vault.create_secret('CHANGE ME: your CRON_SECRET', 'aiki_cron_secret');
  end if;
end $$;

select cron.unschedule('aiki-tick') where exists (select 1 from cron.job where jobname = 'aiki-tick');

select cron.schedule(
  'aiki-tick',
  '30 seconds',
  $$
  select net.http_post(
    url := 'https://CHANGE-ME.example.com/api/internal/tick',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'Authorization', 'Bearer ' || (select decrypted_secret from vault.decrypted_secrets where name = 'aiki_cron_secret')
    ),
    body := '{}'::jsonb,
    timeout_milliseconds := 10000
  );
  $$
);

-- Check it is working (after a minute):
--   select status_code, content from net._http_response order by created desc limit 5;
-- You should see status 200 and {"ok":true,...}. A 401 means the secret here and CRON_SECRET in Vercel differ.
--
-- To stop it:  select cron.unschedule('aiki-tick');
