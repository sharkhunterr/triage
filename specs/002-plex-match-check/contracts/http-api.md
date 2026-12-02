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

## Matching › To settle (the problems found on arrival)

| Method | Path | Notes |
|---|---|---|
| GET | `/plex/checks` | current checks; query `outcome` (repeatable), `kind` (`movie\|series`), `state` (default `open`), `scan` (one scan's results), `page`, `size` (12–96) → `{items, total, counts_by_outcome}`; correct items only in `counts_by_outcome` |
| GET | `/plex/checks/{id}` | full chain, facts, Plex link (`plex_web_url`), corrections, allowed actions; `verdict` (also in the list) for a wrong match, and for a merged item whose ids differ: `manager_wrong` \| `plex_wrong` (#38, #41; no `unsure` since #41); `poster_url` (also in the list): the Radarr/Sonarr poster as of the check (#39) |
| GET | `/plex/checks/{id}/sides` | both sides read afresh (#38): `manager`/`plex` `{title, year, poster_url, overview, runtime, files, ids}`, `file_s`, `verdict`, `reasons`, `unavailable` (a service down: the stored side) |
| GET | `/titles/movie/{tmdb_id}`, `/movies/{radarr_id}/media` | the media sheet (#45): `title, year, overview, runtime, genres, poster_url, images, cast[{name, character, photo_url}], wiki{extract, url, types}`, from the TMDB cache; empty parts without TMDB |
| GET | `/movies/{radarr_id}/frames` | the frames of a Radarr movie's file when Plex has it (#45), else none |
| GET | `/titles/search?q=&year=` | TMDB movie search (#46); 503 without TMDB |
| POST | `/plex/checks/{id}/define` `{tmdb_id}` | both apps hold a wrong title (#46): Plex takes this one (queued, checked, undoable); the check is then ignored with `owner_verdict: manager_wrong` and `defined`, kept on later checks while Plex holds it; 403 in observation, 409 for a series or Radarr's own title |
| POST | `/plex/checks/{id}/replace-in-radarr` `{tmdb_id?}` | Radarr holds the wrong title (#49): replaced by `tmdb_id` (default: Plex's title) on the same folder, files kept, no search; verified, put back on failure; 403 in observation, 409 for a series, a superseded check or Radarr's own title |
| POST | `/radarr/replacements/{id}/undo` | the previous title back in Radarr, the same way (#49) |
| GET | `/plex/checks/{id}/frames` | still images of a problem's file (#44): `frames: [{url, at_s}]`, `match_check.frames` of them (0: none), taken on the first call and kept; 503 without ffmpeg or Plex |
| GET | `/plex/frames/{part_id}/{count}/{index}` | one frame already taken, from Triage's disk only (integers only, owner session, `Cache-Control: private`); 404 otherwise |
| GET | `/plex/items/{rating_key}/poster` | the Plex poster through Triage (digits only, owner session, `Cache-Control: private`); 404 without one |
| POST | `/plex/checks/{id}/recheck` | enqueue a re-check → 202 |
| POST | `/plex/checks/{id}/fix` | body `{candidate_guid?}` (only a title Plex itself offers is applied); 403 `report_mode` in Observation; 409 `not_fixable` unless open `wrong_match`/`unmatched` with one Plex item; → 202 `{queued}` (the worker applies, verifies, reverts on failure) |
| GET | `/plex/checks/{id}/candidates` | Plex candidates for the expected ids (owner chooses when several) |
| POST | `/plex/checks/{id}/ignore` | state → `ignored` |
| POST | `/plex/corrections/{id}/undo` | → 202; sets `auto_fix_blocked` on the item when the correction was automatic |
| GET | `/plex/corrections` | every correction newest first for Activity › History (filter *Matching*); query `q`, `cursor`, `limit` → `{items, next_cursor}` |
| GET | `/plex/tips` | naming tips (US6), same as `GET /status` `tips` |
| GET | `/plex/summary` | `{open_problems, waiting, auto_fixed, last_check_at}` for the dashboard |

## Matching › Check (library scans)

| Method | Path | Notes |
|---|---|---|
| POST | `/plex/scans` | `{manager: radarr\|sonarr, root_folder_path}` → 201 scan |
| GET | `/plex/scans` · `/plex/scans/{id}` | progress, counts per outcome |
| POST | `/plex/scans/{id}/cancel` | |
| POST | `/plex/scans/{id}/fix-certain` | queues a correction of every fixable item, applied only when Plex finds a single title (mode ≠ `report`) → 202 `{queued}` |
| DELETE | `/plex/scans/{id}` | removes a finished scan; its open checks are closed (`scan_deleted`), corrections stay in history |

## Webhooks (*public*, secret-protected)

| Method | Path | Notes |
|---|---|---|
| POST | `/webhooks/radarr?secret=…` | Radarr Connect → Webhook; handles `Download` (import/upgrade) and `Test`; others ignored → 202 |
| POST | `/webhooks/sonarr?secret=…` | Sonarr Connect → Webhook; same events; one check per series per burst |

Wrong or missing secret → 401; unknown event → 202 ignored. The endpoint only enqueues work.

## Status

`GET /status` gains `plex` and `sonarr` service health and `tips: [{key, service, detail, hint}]`
(`naming_hint_missing` for Radarr/Sonarr, R6).
