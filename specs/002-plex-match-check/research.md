# Research: Plex match check

Decisions taken before design. Each item: Decision · Rationale · Alternatives considered.

## R1 — Reading a Plex item's identity and files

- **Decision**: list each watched library with `GET /library/sections/{id}/all?includeGuids=1`
  (paged with `X-Plex-Container-Start/Size`). An item's external identifiers are its `Guid` tags
  (`imdb://tt…`, `tmdb://…`, `tvdb://…`); its top-level `guid` tells the agent: `plex://movie/…` or
  `plex://show/…` (matched by the Plex agents), `local://…` (unmatched), `com.plexapp.agents.*`
  (legacy agents, ids embedded in the guid). Files: movies → `Media/Part@file`; shows →
  `Location@path` (the series folder). A single item is read with
  `GET /library/metadata/{ratingKey}?includeGuids=1`.
- **Rationale**: one call per page gives ids and paths together; no per-episode calls for series.
- **Alternatives**: per-item metadata calls (N calls, too slow for scans); Plex webhooks
  `library.new` (Plex Pass only, and they say *what* was added, not *whether* it matches).

## R2 — Correcting a match ("Fix Match")

- **Decision**: search candidates with
  `GET /library/metadata/{ratingKey}/matches?manual=1&title=<prefix>-<id>&agent=<library agent>`
  using the prefixes Plex staff documented — `imdb-tt…` first for movies, then `tmdb-…`; `tvdb-…`
  then `tmdb-…` for shows (IMDb is not supported for shows) — then apply with
  `PUT /library/metadata/{ratingKey}/match?guid=<candidate guid>&name=<title>&year=<year>` (the call
  python-plexapi's `fixMatch` makes). After any change, re-read the item with `includeGuids=1`:
  the change counts as successful only if the expected external id is now among its `Guid` tags;
  otherwise Triage puts the previous guid back and reports the correction as failed.
- **Rationale**: Plex staff state that the Fix Match title field accepts `imdb-`, `tmdb-`, `tvdb-`
  prefixes; community reports say `tmdb-` is unreliable while `imdb-` (movies) and `tvdb-` (shows)
  work — hence the order and the mandatory post-check. Sources: forums.plex.tv threads
  [Fix match using TMDB or IMDB ID number](https://forums.plex.tv/t/fix-match-using-tmdb-or-imdb-id-number/540072),
  [Help fixing matches with IMDB/TVDB/TMDB numbers](https://forums.plex.tv/t/help-fixing-matches-with-imdb-tvdb-tmdb-numbers/769090),
  [Bug with matching a specific series](https://forums.plex.tv/t/bug-with-matching-a-specific-series/852657)
  (debug log showing `matches?manual=1&title=tmdb-…&agent=tv.plex.agents.series`).
- **Certainty** (FR-019): a correction is "certain" when the id search returns exactly one
  candidate and the post-check confirms the expected id. Several candidates → never automatic; the
  owner picks one in the UI (fallback of the spec's Assumptions).
- **Undo** (FR-022): re-match to the stored previous guid (same PUT); an item that was `local://`
  before is put back with `PUT /library/metadata/{ratingKey}/unmatch`.
- **To validate on a real server** (quickstart step 6): id search works for both agents on the
  owner's Plex version; `PUT …/match` returns 200 and the refresh completes within the post-check
  window (polled up to 60 s).
- **Alternatives**: editing Plex's database (forbidden, unsupported); asking the owner to rename
  folders (prevention, R6, not a correction).

## R3 — Linking a Plex item to a Radarr/Sonarr item

- **Decision**: by folder. Radarr movie `path` / Sonarr series `path`, translated with the path
  mappings (R5), compared with the folder of each Plex item's files (movie: parent folder of each
  `Part@file`; show: `Location@path`). Comparison is case-sensitive on Linux, ignores a trailing
  slash, and is done on normalized POSIX paths.
- **Outcomes**: 0 Plex items for the folder → *not in Plex yet* (inside a watched library) or
  *folder not found in Plex* (no watched library contains it); 1 item → compare ids (R4);
  ≥ 2 items → *split*; one item whose files span several Radarr/Sonarr folders → *merged*.
- **Rationale**: the folder is the only link both sides share reliably; titles are ambiguous.
- **Alternatives**: matching by ids (circular: the ids are what we verify); by title/year (wrong for
  remakes — exactly the failure being detected).

## R4 — Deciding "correct"

- **Decision**: correct ⇔ the Plex item and the manager item share at least one external id
  (movies: tmdb or imdb; series: tvdb, tmdb or imdb). Ids present on both sides but all different →
  *wrong match*; Plex guid `local://` → *unmatched*; no id kind present on both sides →
  *cannot verify*. The request (Seerr, by tmdb id) is compared separately with the manager item:
  different → *manager does not match the request*.
- **Rationale**: FR-007 — titles and years never decide.

## R5 — Path mappings

- **Decision**: ordered list of `{plex_prefix, manager_prefix}` pairs in settings; the first pair
  whose prefix matches is applied (longest prefix wins when several match); no mapping = identity.
  The settings screen previews one Radarr folder and one Sonarr folder translated both ways and
  says whether a Plex item was found there.
- **Rationale**: Plex and the *arr apps usually run in different containers with different mounts.
- **Alternatives**: auto-detection by longest common suffix (fragile; kept as a hint shown in the
  preview, never applied silently).

## R6 — Prevention tip (folder naming)

- **Decision**: read `GET /api/v3/config/naming` on Radarr (`movieFolderFormat`) and Sonarr
  (`seriesFolderFormat`); show the tip when the format contains no `{tmdb…}`/`{imdb…}` token
  (Radarr: `{TmdbId}`/`{ImdbId}` inside `{tmdb-…}`/`{imdb-…}`) resp. no `{tvdb…}`/`{tmdb…}` token
  (Sonarr). Plex honours `{tmdb-…}`, `{imdb-…}`, `{tvdb-…}` hints in folder names (Plex naming
  guidance; community confirmation in the threads of R2).
- **Rationale**: removes most wrong matches at the source; read-only check.

## R7 — Knowing when something was imported

- **Decision**: Radarr and Sonarr webhooks (Settings → Connect → Webhook, events *On Import* /
  *On Upgrade*) on `POST /api/webhooks/radarr` and `/api/webhooks/sonarr`, protected by a shared
  secret in the URL query like the Seerr webhook. Fallback when no webhook: the poller reads
  `GET /api/v3/history/since?date=…&eventType=downloadFolderImported` on each manager every poll
  interval. Both paths enqueue one `match_check` work item per movie/series, de-duplicated within
  a 10-minute burst window (FR-013).
- **Waiting for Plex** (FR-011): the check job re-schedules itself at 2, 5, 10, 20, 40 min… until
  the configured window (default 2 h); then outcome *not in Plex yet*, re-checked once a day.
- **Alternatives**: Plex webhooks (Plex Pass, not a match signal); triggering a Plex library scan
  (out of scope — Plex's own watcher does it; Triage never asks Plex to scan).

## R8 — Pacing and scale

- **Decision**: a scan loads each watched Plex library once (paged, 200 items/page) into an
  in-memory folder index, then checks every Radarr/Sonarr item of the chosen root folder against it
  without further Plex calls; corrections are sequential with 1 s spacing. Import checks read only
  the one Plex item (by folder via the cached index, refreshed if older than 5 min).
- **Rationale**: SC-006 (1 000 items < 30 min) is met with a handful of Plex calls.

## R9 — Where it lives in Triage

- **Decision**: new adapters `plex` and `sonarr` (+ fakes); new domain module `match_check`
  (pure comparison: chain → outcome + facts); new worker jobs `match_check`, `match_scan_start`,
  `match_scan_item`, `match_fix`; new models `match_check`, `plex_correction`, `match_scan`; new
  API router `/api/plex`; new frontend feature `plex` (tab, detail sheet, scan, settings section).
  Audit events reuse `audit_event` with new actions (`plex_fix`, `plex_undo`).
- **Rationale**: same layering as 001; the comparison stays a pure function, fully unit-testable.
