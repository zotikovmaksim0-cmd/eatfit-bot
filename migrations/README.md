# Durable loyalty deployment

1. Run `001_loyalty.sql` as the existing Supabase project owner. Tables are private;
   RPC execution is granted only to the server's existing `service_role`.
2. Before replacing the old service, export any available users.json and preserve
   it securely. Never commit customer exports or credentials. The initial live
   diagnostic reported no users file. If one appears before deployment, migrate
   its profiles before enabling the new server; do not overwrite them with empty state.
3. Set `SUPABASE_SERVICE_ROLE_KEY` in Render secrets, and the existing project URL
   in `SUPABASE_URL`. Never expose the server key in frontend code.
4. Deploy backend first, then frontend. `/version` must report
   `loyalty_storage: supabase`. Missing configuration or database outages fail closed.
5. Existing Supabase auth IDs are reserved as pre-migration accounts. Since lost
   legacy balances cannot be reconstructed reliably, they receive no new welcome
   bonus. Missing profile details must be supplied once, then remain in Postgres.
6. Registration locks the state row and claims unique account/email/phone markers
   in one transaction. General loyalty writes use revision compare-and-swap, so
   concurrent stale snapshots cannot silently overwrite profiles or balances.
7. No user deletion endpoint is provided; welcome markers remain independent of
   the profile snapshot. Do not purge the marker table when editing a profile.

Test: `python3 -m unittest discover -s tests -v`. Database integration tests were
run in a transaction and rolled back: first bonus, repeat registration, and
pre-migration account recovery. No test customer remains.
