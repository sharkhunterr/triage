# Data Model: Plex match check

New tables (Alembic migration `0xx_plex_match_check`) and settings additions. Existing tables are
unchanged except `audit_event`, which gains new `action` values and a nullable `match_check_id`.

## match_check

One comparison for one movie or series (FR-006 – FR-009).

| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| kind | `movie` \| `series` | |
| manager_id | int | Radarr movie id or Sonarr series id |
| manager_title, manager_year | str, int? | for display |
| manager_ids | json | `{tmdb, imdb, tvdb}` (any may be null) |
| manager_folder | str | as Radarr/Sonarr report it |
| request | json? | `{tmdb_id, title, requested_by}` when the portal has a request |
| plex_items | json | list of `{rating_key, library_id, title, year, guid, ids{…}, folders[]}` |
| outcome | str | `correct`, `wrong_match`, `unmatched`, `not_in_plex`, `folder_not_found`, `merged`, `split`, `cannot_verify`, `waiting` |
| request_mismatch | bool | manager item ≠ requested title (independent of `outcome`) |
| facts | json | ids and titles at each step, mapped folder, mapping used |
| trigger | `import` \| `scan` \| `recheck` \| `after_fix` | |
| scan_id | int FK? | when produced by a scan |
| state | `open` \| `fixed` \| `closed` \| `ignored` | `closed` when superseded or item gone |
| auto_fix_blocked | bool | set when the owner undid an automatic correction (FR-022) |
| checked_at | datetime | |
| superseded_by | int FK? | newer check of the same `kind`+`manager_id` |

Rules: one *current* check per (`kind`, `manager_id`) = the latest not superseded; a new check
supersedes the previous one and inherits `auto_fix_blocked`. Correct outcomes are stored (counts,
history) but never listed as problems.

State transitions: `open` → `fixed` (correction succeeded, re-check correct) · `open` → `closed`
(re-check correct by any means, item removed, superseded) · `open` → `ignored` (owner dismisses) ·
`fixed` → `open` (undo).

## plex_correction

A change of one Plex item's match (FR-017 – FR-022).

| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| match_check_id | int FK | the check that led to it |
| rating_key | str | Plex item |
| previous_guid | str | to undo (`local://…` → undo = unmatch) |
| previous_title, previous_year | str, int? | |
| target_ids | json | expected external ids used for the search |
| new_guid | str? | candidate applied |
| new_title, new_year | str?, int? | |
| actor | `owner` \| `triage` | |
| state | `applied` \| `failed` \| `undone` \| `undo_failed` | |
| error | text? | reason shown to the owner |
| created_at, undone_at | datetime | |

## match_scan

| Field | Type | Notes |
|---|---|---|
| id | int PK | |
| manager | `radarr` \| `sonarr` | |
| root_folder_path | str | |
| state | `running` \| `done` \| `cancelled` | |
| total, done | int | progress |
| counts | json | per outcome, filled at the end |
| started_at, finished_at | datetime | |

## Settings additions (`AppSettings`)

```text
sonarr:      { url, api_key* }
plex:        { url, token*, libraries: [library_id…] }
path_mappings: [ { plex_prefix, manager_prefix } … ]     # longest prefix wins
match_check: { enabled: bool = false,
               correction_mode: "report" | "fix_on_click" | "fix_auto" = "fix_on_click",
               wait_window_min: int = 120 (10–1440),
               webhook_secret* }
```

`*` secrets: write-only, shown as `{set: bool}` (Constitution VII). Validation: URLs stripped;
prefixes absolute POSIX paths without trailing slash; libraries must be ids returned by the last
successful Plex test.

## audit_event (extended)

New `action` values: `plex_fix`, `plex_fix_failed`, `plex_undo`, `plex_auto_fix`. New nullable
column `match_check_id`; `from_path`/`to_path` hold `previous_title (year)` → `new_title (year)` for
readability in the existing history view.

## Work item kinds (existing `work_item` table)

`match_check` (`{kind, manager_id, trigger, attempt_until}`), `match_scan_start` (`{scan_id}`),
`match_scan_item` (`{scan_id, kind, manager_id}`), `match_fix` (`{check_id, actor, candidate_guid?}`),
`match_undo` (`{correction_id}`). Same retry/backoff policy as 001.
