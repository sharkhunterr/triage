# Contract: allowed calls to external services — Plex match check

Every call goes through an adapter with a fake in tests (Constitution VIII). Anything not listed
here is forbidden.

## Plex Media Server (header `X-Plex-Token`, `Accept: application/json`)

| Call | Purpose |
|---|---|
| `GET /identity` | connection test, server id for web links |
| `GET /library/sections` | list libraries (`type`, `agent`, `Location`) |
| `GET /library/sections/{id}/all?includeGuids=1` + `X-Plex-Container-Start/Size` | library index (ids, guid, Media/Part files, Location) |
| `GET /library/metadata/{ratingKey}?includeGuids=1` | one item, post-check after a correction; the check sheet's Plex side (`summary`, `thumb`, `duration`, Media/Part files) (#38) |
| `GET /photo/:/transcode?width=342&height=513&minSize=1&upscale=1&url=<item thumb>` | the item's poster, read by Triage for the check sheet; the token stays in the header, never in the browser (#38) |
| `GET /library/metadata/{ratingKey}/matches?manual=1&title=<imdb-…\|tmdb-…\|tvdb-…>&agent=<agent>` | candidates for a correction |
| `PUT /library/metadata/{ratingKey}/match?guid=…&name=…&year=…` | **write** — correction or undo (only after FR-018/FR-019 checks) |
| `GET /library/metadata/{ratingKey}/posters`, `PUT /library/metadata/{ratingKey}/poster?url=` | the posters Plex offers, and **write**: the one to show when Plex shows another title's (#48) |
| Radarr `GET /api/v3/movie/lookup/tmdb`, `DELETE /api/v3/movie/{id}?deleteFiles=false&addImportExclusion=false`, `POST /api/v3/movie` (`addOptions.searchForMovie=false`), `POST /api/v3/command` `RescanMovie` | **write**: replacing a wrong title on the same folder, files kept (#49) |
| `GET /library/metadata/{ratingKey}/allLeaves?X-Plex-Container-Size=1` | a show's first episode, whose file gives the frames (#44) |
| `GET /library/parts/{id}/{stamp}/file.ext` (by ffmpeg, HTTP range requests) | still images of the file for a problem's page (#44); the token in an `X-Plex-Token` header, only a path of this exact shape is read |
| `PUT /library/metadata/{ratingKey}/unmatch` | **write** — undo when the previous state was unmatched |

Never: deleting items, emptying trash, scanning or refreshing libraries, editing metadata fields,
changing library settings.

## Sonarr API v3 (header `X-Api-Key`)

| Call | Purpose |
|---|---|
| `GET /api/v3/system/status` | connection test |
| `GET /api/v3/rootfolder` | root folders for scans |
| `GET /api/v3/series` · `/api/v3/series/{id}` | ids (`tvdbId`, `tmdbId`, `imdbId`), `path`, `rootFolderPath`, title, year |
| `GET /api/v3/history/since?date=…&eventType=downloadFolderImported` | import fallback when no webhook |
| `GET /api/v3/config/naming` | prevention tip (R6) |

Read-only: Triage never writes to Sonarr.

## Radarr API v3 (existing adapter, additions)

| Call | Purpose |
|---|---|
| `GET /api/v3/history/since?date=…&eventType=downloadFolderImported` | import fallback |
| `GET /api/v3/config/naming` | prevention tip |
| `GET /api/v3/movie/{id}` | `runtime` (minutes) and `movieFile.relativePath` / `movieFile.mediaInfo.runTime`: which side of a wrong match is wrong (#38) |

Existing calls (movies, root folders, editor move) unchanged; the match check never moves movies.

## Overseerr / Jellyseerr (existing adapter)

`request_for(tmdb_id)` reused to fill the chain's request step (movies); for series, the request
lookup uses the series' TMDB id when Sonarr provides it. Read-only.

| Call | Purpose |
|---|---|
| `GET /api/v1/settings/public` | `mediaServerType` (1 = Plex): the Plex link means something only with Plex (#40) |
| `GET /api/v1/media?take=100&skip=…&filter=allavailable&sort=mediaAdded` | available titles (`status` 4/5) and their Plex link (`ratingKey`), read at most hourly for detection and cached 10 min for the checks (#40) |
