# Contract: Triage HTTP API additions (`/api/v1`) — Plex match check

Same conventions as 001 (session cookie, `X-Triage-CSRF: 1` on writes, error envelope,
generated OpenAPI client).

## Settings & connections

| Method | Path | Notes |
|---|---|---|
| GET/PATCH | `/settings` | gains `sonarr`, `plex`, `path_mappings`, `match_check` (secrets write-only) |
| POST | `/settings/test/{service}` | `service` adds `sonarr`, `plex` → `{ok, detail, latency_ms}`; Plex detail lists `libraries: [{id, title, type: movie\|show, agent}]`; Sonarr lists `root_folders` |
| GET | `/sonarr/root-folders` | `[{path, accessible, free_space}]` |
| GET | `/plex/libraries` | `[{id, title, type, agent, watched}]` |
| POST | `/plex/path-preview` | `{path, manager: radarr\|sonarr}` → `{plex_path, manager_path, mapping, plex_item?}` |

## Plex tab

| Method | Path | Notes |
|---|---|---|
| GET | `/plex/checks` | current checks; query `outcome` (repeatable), `kind` (`movie\|series`), `state` (default `open`), `page`, `size` (12–96) → `{items, total, counts_by_outcome}`; correct items only in `counts_by_outcome` |
| GET | `/plex/checks/{id}` | full chain, facts, Plex link (`plex_web_url`), corrections, allowed actions |
| POST | `/plex/checks/{id}/recheck` | enqueue a re-check → 202 |
| POST | `/plex/checks/{id}/fix` | body `{candidate_guid?}`; allowed when mode ≠ `report`; 409 if outcome not fixable (`merged`, `split`, `cannot_verify`); → 202 with correction id |
| GET | `/plex/checks/{id}/candidates` | Plex candidates for the expected ids (owner chooses when several) |
| POST | `/plex/checks/{id}/ignore` | state → `ignored` |
| POST | `/plex/corrections/{id}/undo` | → 202; sets `auto_fix_blocked` on the item when the correction was automatic |
| GET | `/plex/summary` | `{open_problems, waiting, last_check_at}` for the dashboard |

## Scans

| Method | Path | Notes |
|---|---|---|
| POST | `/plex/scans` | `{manager: radarr\|sonarr, root_folder_path}` → 201 scan |
| GET | `/plex/scans` · `/plex/scans/{id}` | progress, counts per outcome |
| POST | `/plex/scans/{id}/cancel` | |
| POST | `/plex/scans/{id}/fix-certain` | applies every certain correction of the scan (mode ≠ `report`) → 202 |
| DELETE | `/plex/scans/{id}` | removes a finished scan and its open checks; corrections stay in history |

## Webhooks (*public*, secret-protected)

| Method | Path | Notes |
|---|---|---|
| POST | `/webhooks/radarr?secret=…` | Radarr Connect → Webhook; handles `Download` (import/upgrade) and `Test`; others ignored → 202 |
| POST | `/webhooks/sonarr?secret=…` | Sonarr Connect → Webhook; same events; one check per series per burst |

Wrong or missing secret → 401; unknown event → 202 ignored. The endpoint only enqueues work.

## Status

`GET /status` gains `plex` and `sonarr` service health and `tips: [{key, service, detail}]`
(`naming_hint_missing` for Radarr/Sonarr, R6).
