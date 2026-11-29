# Implementation Plan: Plex match check — catch movies and series Plex matched to the wrong title

**Branch**: `002-plex-match-check` | **Date**: 2026-11-29 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/002-plex-match-check/spec.md` · GitLab #35

## Summary

Triage gains a Plex match check for movies (Radarr) and series (Sonarr). After each import
(Radarr/Sonarr webhook, history polling as fallback) a `match_check` job waits for Plex to pick the
files up, then links the manager item to the Plex item(s) holding its folder (after path mapping)
and compares external ids (pure domain function). Outcomes land in the Matching space (*To settle*); owner-started
scans (*Matching › Check*) check a whole root folder against an in-memory index of the watched
Plex libraries.
Corrections use Plex's own Fix Match calls (search by `imdb-`/`tvdb-`/`tmdb-` id, PUT match), are
verified by re-reading the item's guids, recorded with the previous match, and undoable; the
correction mode setting decides whether they need a click or run automatically when certain.
Constitution 1.1.0 (Principle I) authorises exactly this Plex write. Everything else reuses 001:
adapters + fakes, persistent work queue, scans, audit history, settings, status, i18n.

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript 5.9 on Node 22 LTS (frontend) — unchanged
**Primary Dependencies**: unchanged (FastAPI, Pydantic 2, SQLAlchemy 2 async + aiosqlite, Alembic,
httpx; React 19, Vite 7, TanStack Query, Radix UI, Tailwind 4, react-intl, openapi-typescript).
No new dependency: Plex and Sonarr are plain HTTP via httpx.
**Storage**: same SQLite file; one Alembic migration (3 tables, 1 column)
**Testing**: pytest (unit for the comparison and path mapping; integration with fake Plex/Sonarr/
Radarr; contract tests on recorded Plex/Sonarr payloads), Vitest, Playwright + axe at 360/1280 px
**Target Platform**: unchanged (Linux container, LAN)
**Project Type**: web application (backend + worker, SPA) in one image — unchanged
**Performance Goals**: import → outcome ≤ 30 min after Plex picks the file up (SC-001); scan of
1 000 items < 30 min (SC-006) using one paged read per watched library (R8)
**Constraints**: Plex writes only through FR-017–FR-022 checks; nothing in Sonarr/Seerr written;
works with Plex, Sonarr, Seerr each absent (feature degrades to what is connected)
**Scale/Scope**: libraries up to ~10 000 movies / ~2 000 series; +1 tab, +1 scan type, +1 settings
section; 2 new external services (7 total)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Pre-design and post-design results (identical; design introduced no deviation). Checked against
constitution **1.1.0**.

- [x] **I. Safe automation** — the only new write is Plex `match`/`unmatch`; `fix` refused in
      `report` mode; automatic only in `fix_auto` with a single candidate + post-check; scans
      propose only; `auto_fix_blocked` after an undo; every correction stores `previous_guid` and
      is undoable; files, Sonarr and Seerr never written (external-services contract).
- [x] **II. Configurable categories** — not affected; libraries, mappings and mode are settings.
- [x] **III. Explainable decisions** — each check stores `facts` (ids and titles at every step,
      mapping used) shown in the detail sheet; no AI involved.
- [x] **IV. Rules first, AI second** — not applicable (deterministic id comparison only).
- [x] **V. Source of truth** — Radarr/Sonarr/Plex read as truth; Triage stores only checks,
      corrections, scans; checks are idempotent per (`kind`, `manager_id`) with supersession.
- [x] **VI. Resilience** — Plex/Sonarr outages keep checks `waiting` (no false outcome); retries
      with backoff via `work_item`; Plex and Sonarr health on `/status`.
- [x] **VII. Security** — Plex token, Sonarr key, webhook secret write-only; webhooks
      secret-protected; fix/undo endpoints authenticated + CSRF, authorised server-side.
- [x] **VIII. Test-first** — fakes for Plex and Sonarr; tests for every outcome, path mapping,
      correction success/failure/undo, auto-block, outage, idempotency, auth.
- [x] **IX. UX & accessibility** — Plex tab and sheet follow the review-queue patterns; EN/FR;
      axe at two widths; empty states ("no problem found", "connect Plex to start").
- [x] **X. Observability** — JSON logs carry `match_check_id`, `rating_key`; corrections appear in
      the history; status shows last check time.
- [x] **XI. Simplicity** — no new dependency or datastore; comparison is one pure module; one
      work-queue mechanism reused.

## Project Structure

### Documentation (this feature)

```text
specs/002-plex-match-check/
├── plan.md              # This file
├── research.md          # R1–R9: Plex identity/files, Fix Match calls, linking, outcomes, …
├── data-model.md        # match_check, plex_correction, match_scan, settings additions
├── quickstart.md        # end-to-end validation against a test Plex/Radarr/Sonarr
├── contracts/
│   ├── http-api.md          # new endpoints, webhooks, status additions
│   └── external-services.md # allowed Plex/Sonarr/Radarr calls (writes listed explicitly)
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (additions to the 001 layout)

```text
backend/
├── migrations/versions/      # + plex_match_check migration
├── src/triage/
│   ├── adapters/plex.py       # library index, item, matches, match/unmatch
│   ├── adapters/sonarr.py     # series, root folders, history, naming
│   ├── adapters/radarr.py     # + history since, naming config
│   ├── domain/match_check.py  # chain → outcome + facts (pure)
│   ├── domain/paths.py        # path mappings (pure)
│   ├── models/match.py        # MatchCheck, PlexCorrection, MatchScan
│   ├── worker/match.py        # match_check (wait loop), match_fix, match_undo
│   ├── worker/match_scan.py   # match_scan_start, match_scan_item
│   ├── worker/poller.py       # + import fallback (history since)
│   ├── api/plex.py            # /plex/* router
│   ├── api/webhooks.py        # + /webhooks/radarr, /webhooks/sonarr
│   └── core/settings.py       # + sonarr, plex, path_mappings, match_check
└── tests/{unit,integration,contract}/   # + fakes and recorded payloads for Plex and Sonarr

frontend/src/
├── features/plex/            # tab (list + filters + pagination), detail sheet, scan, fix/undo
├── features/settings/        # + Plex, Sonarr, path mappings, match check sections
├── features/dashboard/       # + open Plex problems card
├── features/status/          # + Plex, Sonarr health, naming tips
└── i18n/{en,fr}.json         # + plex.* keys
```

**Structure Decision**: unchanged web-application layout; the feature is a vertical slice
(adapters → domain → worker → API → UI) beside the sorting slice, sharing infrastructure only.

## Complexity Tracking

| Item | Why | Simpler alternative rejected because |
|---|---|---|
| Constitution amended to 1.1.0 (Principle I: Plex match writes) | Stories 2 and 4 need a write outside Radarr root folders | Report-only would leave every fix to the owner in Plex; the owner asked for a configurable correction mode |
| Post-check + automatic revert after each Plex write | Plex's id search is unreliable for `tmdb-` (R2) | Trusting the PUT result alone could leave a wrong match labelled "fixed" |
| In-memory library index per scan | SC-006 (1 000 items < 30 min) | One Plex call per item is too slow and loads Plex |

## UI decisions after review (2026-11-29)

- The navigation groups the feature in a **Matching** space ("Correspondances") with two tabs that
  mirror Movie sorting: *To settle* (`/plex`, problems found on arrival) and *Check* (`/plex/scans`,
  library scans). The separate *Naming* page was dropped: the US6 tip is a banner on *Check* and an
  entry in Settings › Status.
- Correction modes are labelled *Observation* / *Fix on click* / *Automatic*.
- Plex corrections join the one history (Activity › History) with a type filter
  *Everything / Sorting / Matching*, kept in the URL; undo is offered there and in the check sheet.
