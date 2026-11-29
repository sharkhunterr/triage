# Tasks: Plex match check — catch movies and series Plex matched to the wrong title

**Input**: Design documents from `/specs/002-plex-match-check/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md · GitLab #35

**Tests**: required (Constitution VIII). Within each story, tests are written first and must fail
before the implementation tasks of that story start. Plex and Sonarr are replaced by the fakes of
T005–T006; no test calls a live service.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: user story from spec.md (US1–US6)
- Paths are relative to the repository root (`backend/`, `frontend/`)

---

## Phase 1: Setup

**Purpose**: recorded payloads and migration skeleton; no new dependency (plan.md).

- [X] T001 [P] Record anonymised Plex payloads (`/identity`, `/library/sections`, a movie section page and a show section page with `includeGuids=1` — matched `plex://` items with imdb/tmdb/tvdb Guid tags, one `local://` unmatched item, one movie with two Parts in two folders, one folder holding two items —, `/library/metadata/{key}?includeGuids=1`, `/matches?manual=1` with one and with several candidates) in backend/tests/contract/payloads/plex/
- [X] T002 [P] Record anonymised Sonarr v3 payloads (`system/status`, `rootfolder`, `series` list with tvdbId/tmdbId/imdbId/path, `history/since` import events, `config/naming`) and Radarr additions (`history/since`, `config/naming`) in backend/tests/contract/payloads/sonarr/ and backend/tests/contract/payloads/radarr/
- [X] T003 [P] Record sample Radarr and Sonarr webhook bodies (`Download` with `isUpgrade` false/true, `Test`) in backend/tests/contract/payloads/webhooks/

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: data model, adapters with fakes, settings (incl. path mapping, US5's backend), pure
comparison. No user story can start before this phase is complete.

### Data model

- [X] T004 Create models `MatchCheck`, `PlexCorrection`, `MatchScan` per data-model.md in backend/src/triage/models/match.py, register them in backend/src/triage/models/__init__.py, and add nullable `match_check_id` to `AuditEvent` in backend/src/triage/models/work.py; generate migration backend/migrations/versions/0007_plex_match_check.py (tables, indexes on (`kind`,`manager_id`), `state`, `outcome`) and extend backend/tests/integration/test_migrations.py to upgrade/downgrade it

### Adapters and fakes (contracts/external-services.md)

- [X] T005 [P] Implement the Plex adapter (identity, sections, paged section index with `includeGuids=1` parsing `guid`, `Guid` ids, `Media/Part@file`, `Location@path`; item by ratingKey; `matches` search by `imdb-`/`tmdb-`/`tvdb-` id with the library agent; `match` PUT; `unmatch` PUT; web URL builder; only the calls listed in the contract) with typed results in backend/src/triage/adapters/plex.py and adapters/types.py, and its in-memory fake (libraries, items, scriptable match outcomes incl. "PUT ok but guid unchanged", outages) in backend/tests/fakes/plex.py
- [X] T006 [P] Implement the Sonarr adapter (status, root folders, series, series by id, history since with `downloadFolderImported`, naming config; read-only) in backend/src/triage/adapters/sonarr.py and its fake in backend/tests/fakes/sonarr.py
- [X] T007 [P] Extend the Radarr adapter with `history_since` and `naming_config` in backend/src/triage/adapters/radarr.py and its fake in backend/tests/fakes/radarr.py
- [X] T008 Wire Plex and Sonarr into the adapter factory and app state (optional, built from settings) in backend/src/triage/adapters/factory.py and backend/src/triage/app/state.py; inject the fakes in backend/tests/conftest.py
- [X] T009 [P] Write contract tests for the Plex, Sonarr and Radarr additions against the payloads of T001–T002 (id parsing for `plex://`, `local://`, legacy `com.plexapp.agents.*` guids; folder extraction for movies and shows; candidate parsing) in backend/tests/contract/test_plex_sonarr.py

### Settings and path mapping (US5 backend)

- [X] T010 Add `SonarrSettings`, `PlexSettings` (url, token secret, libraries), `PathMapping` list and `MatchCheckSettings` (enabled, correction_mode, wait_window_min, webhook_secret secret) with validation and secret handling to backend/src/triage/core/settings.py (SECRETS map included)
- [X] T011 [P] Write unit tests for path mapping (longest prefix wins, identity without mapping, trailing slashes, both directions, no partial-segment match `/movies2` vs `/movies`) in backend/tests/unit/test_paths.py
- [X] T012 Implement path mapping (`to_plex`, `to_manager`, `normalize`) in backend/src/triage/domain/paths.py
- [X] T013 Extend settings API: `POST /settings/test/{sonarr,plex}` (Plex lists libraries with type/agent; Sonarr lists root folders), `GET /sonarr/root-folders`, `GET /plex/libraries`, `POST /plex/path-preview` per contracts/http-api.md in backend/src/triage/api/settings.py and a new backend/src/triage/api/plex.py router registered in backend/src/triage/app/main.py
- [X] T014 [P] Write integration tests for the settings additions (secrets write-only, connection tests ok/failing, library list, path preview with and without a matching Plex item) in backend/tests/integration/test_plex_settings.py
- [X] T015 Add Plex and Sonarr to service health on `/status` in backend/src/triage/domain/health.py and backend/src/triage/api/status.py

### Pure comparison (research R3, R4)

- [X] T016 [P] Write unit tests for the comparison: correct by tmdb, by imdb, by tvdb; wrong match; unmatched (`local://`); not in Plex; folder not found; split; merged; cannot verify; request mismatch independent of outcome; titles/years never decide (remake pair, US/UK series) in backend/tests/unit/test_match_check.py
- [X] T017 Implement `compare(chain) -> Outcome(kind, facts)` and the chain builder (manager item + request + Plex items found by mapped folder in a library index) as pure functions in backend/src/triage/domain/match_check.py

### Frontend foundations

- [X] T018 Regenerate the API client (`npm run gen:api`) after T013 and add `plex` and `sonarr` keys to frontend/src/i18n/en.json and frontend/src/i18n/fr.json (section skeleton)
- [X] T019 Add Settings sections Plex (URL, token, test, library picker), Sonarr (URL, key, test), path mappings editor with live preview, and Plex match check (on/off, correction mode with plain-language help, waiting window, webhook URLs to copy) in frontend/src/features/settings/
- [X] T020 [P] Show Plex and Sonarr health on the status page in frontend/src/features/status/

**Checkpoint**: Plex and Sonarr are connected and mapped, health is visible, and the comparison is
proven by unit tests (covers US5).

---

## Phase 3: User Story 1 — A wrong Plex match on a new arrival is caught and shown to me (Priority: P1) 🎯 MVP

**Goal**: after each Radarr/Sonarr import, Triage waits for Plex, checks the match, and lists
problems in the Plex tab.

**Independent Test**: import a movie Plex matches to another title → it appears as "wrong match"
with expected/actual titles and an "Open in Plex" link; a correctly matched import is recorded as
correct and not listed; same for a series (one line per series).

### Tests for User Story 1

- [X] T021 [P] [US1] Write integration tests for webhooks `/webhooks/radarr` and `/webhooks/sonarr` (secret required, `Download` enqueues one `match_check`, burst de-duplication per series, `Test` and unknown events ignored) in backend/tests/integration/test_match_webhooks.py
- [X] T022 [P] [US1] Write integration tests for the `match_check` job (Plex has the item → outcome recorded; Plex not yet → re-scheduled at increasing delays until the window ends → `not_in_plex`; Plex unreachable → stays waiting, no outcome; new check supersedes the previous and closes it when correct; request mismatch recorded) in backend/tests/integration/test_match_job.py
- [X] T023 [P] [US1] Write integration tests for the import fallback poller (history since on Radarr and Sonarr enqueues checks once, nothing when the feature is off) in backend/tests/integration/test_match_poller.py
- [X] T024 [P] [US1] Write integration tests for `GET /plex/checks` (filters, pagination 12–96, correct only counted), `GET /plex/checks/{id}` (chain, facts, `plex_web_url`, allowed actions per mode), `POST …/recheck`, `POST …/ignore`, `GET /plex/summary` in backend/tests/integration/test_plex_api.py

### Implementation for User Story 1

- [X] T025 [US1] Implement Radarr/Sonarr webhook endpoints (secret check, event filter, enqueue with 10-min burst key) in backend/src/triage/api/webhooks.py
- [X] T026 [US1] Implement the `match_check` job (load manager item + request via Seerr adapter, library index cached 5 min, compare, persist `MatchCheck` with supersession and inherited `auto_fix_blocked`, re-schedule at 2/5/10/20/40… min within `wait_window_min`, daily re-check of `not_in_plex`, wait on outage) in backend/src/triage/worker/match.py and register the job kind in backend/src/triage/worker/jobs.py
- [X] T027 [US1] Add the import fallback (history since last poll, per manager) to backend/src/triage/worker/poller.py, active only when the match check is enabled
- [X] T028 [US1] Implement read endpoints and actions `GET /plex/checks`, `GET /plex/checks/{id}`, `POST /plex/checks/{id}/recheck`, `POST /plex/checks/{id}/ignore`, `GET /plex/summary` in backend/src/triage/api/plex.py (JSON logs with `match_check_id`)
- [X] T029 [US1] Regenerate the API client and build the Plex tab (problems first, filters by outcome and movies/series, pagination like the review queue, empty states "no problem found" / "connect Plex to start") and the navigation entry in frontend/src/features/plex/ and frontend/src/shell/
- [X] T030 [US1] Build the check detail sheet (expected vs Plex title with years, outcome explained in plain words, facts table, "Open in Plex", re-check, ignore) in frontend/src/features/plex/
- [X] T031 [P] [US1] Add the open Plex problems card to the dashboard in frontend/src/features/dashboard/
- [X] T032 [P] [US1] Add US1 strings (outcomes, help texts, empty/error states) to frontend/src/i18n/en.json and fr.json
- [X] T033 [US1] Write the e2e test (Plex tab lists a wrong match and opens its sheet; axe at 360 and 1280 px, EN and FR) in frontend/tests/e2e/plex.spec.ts

**Checkpoint**: wrong matches on new arrivals are visible in Triage without opening Plex.

---

## Phase 4: User Story 2 — I fix a wrong match from Triage in one tap (Priority: P1)

**Goal**: "Fix in Plex" applies Plex's match to the expected title, verified and undoable.

**Independent Test**: in mode "report and fix on click", fix a listed wrong match → Plex shows the
expected title, history records before/after, undo restores the previous match; in "report only"
no fix action is offered.

### Tests for User Story 2

- [X] T034 [P] [US2] Write integration tests for `match_fix` (single candidate → applied, re-check correct, check `fixed`; post-check fails → previous guid restored, correction `failed`, item stays open with reason; several candidates without `candidate_guid` → refused; `merged`/`split`/`cannot_verify` → 409; mode `report` → 403) in backend/tests/integration/test_match_fix.py
- [X] T035 [P] [US2] Write integration tests for `match_undo` (re-match previous guid; previous `local://` → unmatch; check back to `open`; audit `plex_undo`) and for the audit trail entries in backend/tests/integration/test_match_undo.py

### Implementation for User Story 2

- [X] T036 [US2] Implement `match_fix` (search candidates by id order imdb→tmdb for movies, tvdb→tmdb for shows; apply `match`; poll the item up to 60 s for the expected id; revert on failure; persist `PlexCorrection`; audit `plex_fix`/`plex_fix_failed`) and `match_undo` in backend/src/triage/worker/match.py
- [X] T037 [US2] Implement `GET /plex/checks/{id}/candidates`, `POST /plex/checks/{id}/fix` (mode and outcome guards, optional `candidate_guid`), `POST /plex/corrections/{id}/undo` in backend/src/triage/api/plex.py, authorised server-side with CSRF
- [X] T038 [US2] Add fix / choose-candidate / undo actions to the detail sheet and corrections to the activity history view (previous → new, actor) in frontend/src/features/plex/ and frontend/src/features/activity/
- [X] T039 [P] [US2] Add US2 strings to frontend/src/i18n/en.json and fr.json and extend frontend/tests/e2e/plex.spec.ts with fix and undo

**Checkpoint**: the owner settles a wrong match in one tap and can always undo it.

---

## Phase 5: User Story 3 — I scan a whole library for existing wrong matches (Priority: P2)

**Goal**: an owner-started scan of a Radarr or Sonarr root folder lists every gap, changes nothing.

**Independent Test**: scan a folder with a wrong match, a correct item and an item missing from
Plex → progress, cancel, results grouped by outcome; nothing changed in Plex in any mode.

### Tests for User Story 3

- [X] T040 [P] [US3] Write integration tests for match scans (one library index per scan; one check per item; progress and cancel; counts per outcome; zero Plex writes in all three modes; `fix-certain` applies only single-candidate fixable items; delete keeps corrections) in backend/tests/integration/test_match_scan.py

### Implementation for User Story 3

- [X] T041 [US3] Implement `match_scan_start` and `match_scan_item` jobs in backend/src/triage/worker/match_scan.py (register kinds in backend/src/triage/worker/jobs.py)
- [X] T042 [US3] Implement `POST/GET /plex/scans`, `GET /plex/scans/{id}`, `POST …/cancel`, `POST …/fix-certain`, `DELETE /plex/scans/{id}` in backend/src/triage/api/plex.py
- [X] T043 [US3] Add the Plex scan screen (folder picker for Radarr and Sonarr root folders, progress, cancel, grouped results, "fix all certain") in frontend/src/features/plex/ reusing the scans patterns of frontend/src/features/scans/ — shipped as Matching › Check (`/plex/scans`, ScansPage.tsx)
- [X] T044 [P] [US3] Add US3 strings to frontend/src/i18n/en.json and fr.json

**Checkpoint**: the backlog of wrong matches can be found and cleaned safely.

---

## Phase 6: User Story 4 — Certain wrong matches are fixed without me (Priority: P2)

**Goal**: in mode "fix automatically", certain wrong matches on new arrivals are corrected alone.

**Independent Test**: automatic mode, break a match on an import → corrected and recorded as
automatic with undo; a case without a certain target stays listed; after an undo the item is never
re-corrected automatically.

### Tests for User Story 4

- [X] T045 [P] [US4] Write integration tests for automatic correction (only `wrong_match`/`unmatched` with a single candidate; never `merged`/`split`/`cannot_verify`/request mismatch; never during scans; `auto_fix_blocked` after undo prevents a second automatic fix; manual state change before the job runs wins) in backend/tests/integration/test_match_auto.py

### Implementation for User Story 4

- [X] T046 [US4] Enqueue `match_fix` with actor `triage` from the `match_check` job when mode is `fix_auto` and the guards pass, and set `auto_fix_blocked` on undo of an automatic correction, in backend/src/triage/worker/match.py and backend/src/triage/api/plex.py
- [X] T047 [US4] Show automatic corrections on the dashboard card and in the history (label "corrigé automatiquement", undo) in frontend/src/features/dashboard/ and frontend/src/features/plex/
- [X] T048 [P] [US4] Add US4 strings to frontend/src/i18n/en.json and fr.json

**Checkpoint**: certain cases need no action; everything else still waits for the owner.

---

## Phase 7: User Story 6 — Triage tells me how to prevent wrong matches (Priority: P3)

**Goal**: a status-page tip when Radarr/Sonarr folder naming lacks the Plex id hint.

**Independent Test**: Radarr folder format without `{tmdb-…}` → tip shown; with it → no tip; same
for Sonarr with `{tvdb-…}`.

- [X] T049 [P] [US6] Write unit tests for the naming check (Radarr formats with/without `{tmdb-{TmdbId}}`/`{imdb-{ImdbId}}`; Sonarr with/without `{tvdb-{TvdbId}}`/`{tmdb-…}`) in backend/tests/unit/test_naming_hint.py
- [X] T050 [US6] Implement the naming check and expose `tips` in `GET /status` in backend/src/triage/domain/health.py and backend/src/triage/api/status.py
- [X] T051 [US6] Show the tips on the status page (and as a banner on Matching › Check; the separate Naming page was dropped) with the exact format to add and why, in EN/FR, in frontend/src/features/status/ and frontend/src/i18n/

---

## Phase 8: Polish & Cross-Cutting Concerns

- [X] T052 [P] Update README.md (Plex match check highlight, screenshots of the Plex tab, webhook setup for Radarr/Sonarr, path mapping example)
- [X] T053 [P] Review EN/FR wording of every new string with the existing glossary in frontend/src/i18n/
- [X] T054 Run ruff, mypy strict, Biome, the full backend and frontend test suites and Playwright+axe; fix findings
- [X] T055 Security review of the new surface (webhook secrets, write endpoints auth/CSRF, secrets never serialized, Plex calls limited to the contract) with Bandit/Semgrep/Trivy as in CI
- [ ] T056 Validate quickstart.md steps 1–12 against a test Plex/Radarr/Sonarr; record the confirmed Plex version and the R2 findings in research.md
- [ ] T057 Add a `# vX.Y.Z` block for the release in GITHUB_RELEASES.md and CHANGELOG.md (only when a release is requested)

---

## Dependencies & Execution Order

### Phase dependencies

- **Setup (1)** → **Foundational (2)** → user stories.
- **US1 (Phase 3)** depends on Foundational (adapters T005–T008, settings T010, comparison T017).
- **US2 (Phase 4)** depends on US1's job and API (T026, T028).
- **US3 (Phase 5)** depends on Foundational and reuses US1's persistence (T026); fix-certain uses
  US2's `match_fix` (T036).
- **US4 (Phase 6)** depends on US2 (T036).
- **US6 (Phase 7)** depends only on Foundational (T007, T015).
- **Polish (8)** after the stories planned for the release.

### Within each story

Tests first (they must fail), then backend jobs/endpoints, then frontend, then strings and e2e.

### Parallel opportunities

- Setup: T001–T003 together.
- Foundational: adapters T005–T007 together; T011, T014, T016 together; frontend T019–T020
  alongside backend once T013 is merged.
- US1: tests T021–T024 together; T031, T032 alongside T029–T030.
- After US2: US3 and US4 in parallel; US6 at any time after Foundational.

### Parallel example: User Story 1

```text
Together: T021 webhooks · T022 job · T023 poller · T024 API tests
Then:     T025 webhooks → T026 match_check job → T027 poller → T028 API
Together: T029 tab · T031 dashboard card · T032 strings → T030 sheet → T033 e2e
```

## Implementation Strategy

### MVP first

1. Phases 1–2 (payloads, model, adapters, settings, comparison) → covers US5.
2. Phase 3 (US1) → wrong matches on arrivals visible in the Plex tab.
3. **Stop and validate** with quickstart.md steps 1–5 (report-only value without any Plex write).

### Incremental delivery

4. US2 fix + undo (validates research R2 on the real Plex: quickstart step 6).
5. US3 scans → backlog cleanup.
6. US4 automatic mode.
7. US6 naming tip.
8. Polish → release (version decided at release time).
