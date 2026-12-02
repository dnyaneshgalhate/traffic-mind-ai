-- Row Level Security. The backend writes with the service-role key, which bypasses RLS.
-- The anon and authenticated roles get NO access: the browser never talks to Supabase directly.
alter table public.events enable row level security;
alter table public.events force row level security;
revoke all on public.events from anon, authenticated;
-- No permissive policies are created on purpose. To let signed-in dashboard users READ events later, add:
--   create policy "read events" on public.events for select to authenticated using (true);
