# M+2: one-time Sheets CSV migration

Run from the repository root with the base Python requirements (including the
legacy identity helpers) and psycopg 3. No Google credentials or live Sheets
access are used. Start with synthetic data in a disposable database.

1. For a cutover, drain pending writes, pause edits and take one consistent,
   private snapshot of all five sheets. Keep the originals encrypted, outside
   Git: they can contain passwords, contact details and private notes.
2. Download each tab as UTF-8 comma-separated CSV, with the original header
   row, naming the files as below. Keep IDs as text (no scientific notation)
   and prefer ISO dates. Do not mix exports from different points in time.
3. Validate offline. This reads the whole snapshot into memory, prints target
   row counts only, and does **not** connect to PostgreSQL:

   ```sh
   python -m m2_api.transfer import /private/snapshot
   ```

4. Initialize a dedicated empty database with `m2_api/schema.sql` separately.
   Set `M2_DATABASE_URL` via the environment to the intended PostgreSQL DSN
   with a trusted search path. Keep writers stopped. After reviewing counts:

   ```sh
   python -m m2_api.transfer import /private/snapshot --apply
   python -m m2_api.transfer export /private/new-reports
   ```

   Apply revalidates the files, then locks all six M+2 tables against writes
   without waiting, checks that **every** table is empty, and inserts in one
   transaction. No schema creation, overwrite, upsert, seeding or resume.
   A validation or SQL error aborts the load. A lost connection at commit
   can leave the outcome unknown: inspect the target before retrying.
5. Reconcile counts, scored events, points and monthly totals by owner against
   the frozen source before switching clients. Keep the original snapshot and
   a PostgreSQL backup; the reports are **not** a restore format. If checks
   fail, keep clients on the original system and rehearse again in a fresh DB.

## CSV contract

All files are required, even for empty tabs (header only). Column order does
not matter. The minimum headers are shown below; include all available
columns from `tt_core.constants.SHEET_SCHEMAS` to retain links and details.
Unknown or duplicate headers and ragged nonblank rows fail validation.

| File | Minimum headers | Rules |
| --- | --- | --- |
| `users.csv` | `username,password,role` | At least one account. Member, Leader or Guest; optional `recruit`, `must_change`. |
| `prospects.csv` | `id,username,list_type,name` | `sales` or `recruit`; optional `fyc`, `factfind`, `coverage`, `selling_products`, HTTPS `proposal_url`. |
| `activities.csv` | `id,username,date,type,points` | Nonnegative integer points, including zero; original scores are not recomputed. |
| `followups.csv` | `id,username,track,person,status` | `做數` or `招募`; `open`, `won`, `done` or `paused`. Open reminders need `next_action` and `next_date`. Supply event dates as described below. |
| `monthly_fyc.csv` | `username,month,amount` | One row per owner and `YYYY-MM`, `YTD` or `MDRT_2027`. Money must fit `numeric(16,2)` without rounding. |

- Logins are unique ignoring case; owners must match exactly. Inactive members
  retain history but cannot log in. Guest roles and reserved guest names are
  disabled and cannot own records. Plaintext cells are normalized and hashed
  with `tt_core.passwords`; valid existing hashes are retained. Starter
  passwords (including already hashed ones) and explicit change flags force
  reset. Blank passwords and malformed PBKDF2 hashes are rejected.
- Keep `customer_id` and `case_id` together or both blank. Explicit values
  remain opaque. Legacy row IDs normalize `1.0` to `1` without floating-point
  conversion and must be unique per owner and sheet. Missing prospect or
  follow-up identities use `tt_core.customers.identity`, never a name match.
  One prospect per case; its name takes precedence. The open reminder wins,
  otherwise the most recently updated/created follow-up sets current state.
  Conflicting links, multiple opens or ambiguous latest records fail.
- Only `followups.activity_id` links a scored activity to one follow-up for
  the same owner. This becomes **one** event with the activity ID and points,
  preserving distinct private notes together. Unpaired follow-ups keep their
  IDs and have NULL points (`followup:` prefix on ID collision). Historical
  activities without links keep their points and a NULL case. An explicit
  activity case must exist and match its customer and owner.
- Dates accept `YYYY-MM-DD`, `YYYY/M/D` or Hong Kong `D/M/YYYY`, not US
  month-first. Naive timestamps use `Asia/Hong_Kong`; ISO offsets are
  converted before deriving calendar dates. A linked activity supplies the
  date, otherwise use `act_date`, then `created_at` or `updated_at`. An
  explicit activity date cannot follow its due date or be in the future.
  Missing event times default to local midnight.
- The target schema does not retain sheet-only fields such as user avatars,
  teams, last-read times, prospect year/quarter/category, FYC source metadata
  or separate sheet row IDs for merged rows. Sessions and retry receipts
  are not migrated.

## Reports and tests

`export` needs a **new directory** under an existing private parent. It uses
one read-only repeatable-read snapshot to write `users.csv`, `cases.csv`,
`events.csv` and `monthly_fyc.csv` in UTF-8 with BOM and HK timestamps.
No passwords, hashes, sessions, client names, private notes, next actions,
products, coverage or proposal links. Reports still contain internal usernames,
IDs, stages, outcomes and financial figures: restrict access. Formula-like
text is apostrophe-prefixed; disable automatic conversion in Sheets to keep
IDs intact. Only use reports after a successful exit.

Run `python -m pytest -q m2_api/tests/test_transfer.py`. PostgreSQL tests skip
unless `M2_TEST_DATABASE_URL` names a disposable test database with schema
creation privileges. Each uses and drops a random isolated schema.
