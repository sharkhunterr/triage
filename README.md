<p align="center">
  <img src="frontend/public/favicon.svg" alt="" width="72">
</p>

<h1 align="center">Triage</h1>

<p align="center">
  Sorts newly requested movies into the right Radarr library — with your own rules, a local AI,
  and you in the loop whenever it is not sure.
</p>

---

Household members request movies in **Overseerr** or **Jellyseerr**; the movies land in an *intake*
root folder in **Radarr** (say `Nouveaux/Non triés`). Until now someone had to open Radarr and move
each one to *Movies* or *Animation* by hand.

Triage does it for you:

1. It watches the intake folder (and reacts instantly to the request portal's webhook).
2. It reads each movie's metadata — genres, keywords, production companies, age rating, language —
   and scores it against **your categories**.
3. When the rules are not conclusive, it asks a **local AI** (Ollama), which reads your category
   descriptions and the movie's overview.
4. Confident? The movie is moved to the right library through Radarr. In doubt? It stays where it is,
   and you get an **email with one-click choices** and a review queue on your phone.

![Dashboard](docs/images/dashboard.png)

## Highlights

- **At a glance** — the dashboard puts what waits for you first, with one tap to decide or to apply
  the confident proposals, then the week's trend, the last 30 days (Triage's own moves apart from
  yours), how full each library is and the state of every service.
- **Your categories, not ours** — *Movies / Animation* is just a preset. Documentaries, kids, concerts,
  languages: any split works, each with its own rules, library, and plain-language description.
- **Safe by default** — starts in **preview mode**: Triage proposes, you apply. It never moves a movie
  it is unsure about, never deletes anything, and never touches movies outside the intake folder.
- **Explainable** — every decision lists the facts it used, the weight of each, the AI's reasoning
  (labelled as interpretation), and the final confidence.
- **Scans** — check a whole folder at once: the intake backlog, or an existing library to find the
  cartoons hiding among your films. Scans only propose.
- **Requests keep working** — a move only changes the movie's root folder through Radarr's editor;
  the movie entry is never recreated, so requests keep following it. Works with **Overseerr** and
  **Jellyseerr** alike.
- **A queue that scales** — the review queue comes a page at a time (12 to 96 movies), even with
  hundreds of proposals, and a movie's sheet always takes you back where you came from.
- **Works without the AI** — rules alone sort most movies; the AI only helps with the ambiguous ones
  (adult animation, live action mixed with animation…).
- **Plex matches, checked** — when Radarr or Sonarr imports a movie or a series, Triage checks that
  Plex matched it to the same title (by TMDB, IMDb and TVDB ids). Wrong matches are listed, fixed in
  one tap or automatically when the right title is certain, and every correction can be undone.
- **Phone and desktop**, English and French, light and dark.

| Review queue | A decision, explained | On a phone |
|---|---|---|
| ![Review](docs/images/review.png) | ![Decision](docs/images/decision.png) | ![Mobile](docs/images/mobile-dashboard.png) |

| Categories and rules | Scan a library | Settings |
|---|---|---|
| ![Categories](docs/images/category-editor.png) | ![Scan](docs/images/scan.png) | ![Settings](docs/images/settings.png) |

## Quick start

```yaml
services:
  triage:
    image: sharkhunterr/triage:latest
    container_name: triage
    ports:
      - "9393:9393"
    volumes:
      - ./config:/config
    environment:
      - TZ=Europe/Paris
      - PUID=1000
      - PGID=1000
    restart: unless-stopped
```

On **Unraid**: map the container path `/config` to `/mnt/user/appdata/triage`, port `9393`, set
`PUID=99` and `PGID=100`, and use this icon URL:
`https://raw.githubusercontent.com/sharkhunterr/triage/main/docs/images/icon.png`.

Open `http://<host>:9393` and create your account. A **setup wizard** then walks you through it,
with a *Test* button for every service:

![Setup wizard](docs/images/wizard.png)

1. **Radarr** — address and API key.
2. **Intake folder** — the root folder where requested movies land.
3. **Categories** — apply the *Movies / Animation* preset and pick a library for each category.
4. Optional: **TMDB**, the local AI (**Ollama**), **email**, **Overseerr / Jellyseerr** — each can be
   skipped and added later.
5. **Mode** — start in **preview** (Triage proposes, you apply), and scan the intake folder right away.

Run it again at any time from *Settings › Run the setup wizard*; everything stays editable in Settings
and Categories.

What the optional services bring:

- **TMDB** API key — adds the full list of production companies and age ratings.
- **Ollama** address and model (e.g. `qwen3:8b`, `mistral:7b`) — the local AI for ambiguous movies.
- **Email** (SMTP) — the one-click review email.
- **Overseerr / Jellyseerr** — shows who requested a movie, and its webhook makes sorting immediate:
  *Settings › Notifications › Webhook*, URL `http://<triage>:9393/api/v1/webhooks/seerr`, the secret
  generated by Triage in *Authorization Header*, events *Request Approved* and
  *Request Automatically Approved*.

Want to look around first? `TRIAGE_DEMO=1` runs Triage on a small built-in library — nothing to
connect.

## How a movie is scored

Each rule that matches adds its weight (1–100) to its category; a *decisive* rule settles the category
on its own. The **fallback** category (e.g. *Movies*) gets a base score when no other category found
anything. Confidence is `top / (top + second + 20)`, so a single weak signal never looks certain.

A movie is moved when the confidence reaches the **threshold** (80 % by default) and the two best
categories are far enough apart (**margin**, 20 by default). Otherwise — and when the AI is consulted
but unsure, unreachable, or slow — it waits for you. The AI's choice counts as one more signal
(`AI weight × its confidence`) and can never override a decisive rule.

## Plex match check

Optional, under **Matching** in the menu. Settings › Connections: Plex (address and token, then
the libraries to watch) and Sonarr. Settings › Matching:

- **Path mappings** when Plex and Radarr/Sonarr see the same folders under different paths, e.g.
  Plex `/data/movies` ↔ Radarr `/movies`; the preview shows a real folder and the Plex item found.
- **Correction mode**: *Observation* (Triage only informs, you fix in Plex), *Fix on click*
  (one tap per item) or *Automatic* (certain cases are fixed alone, the rest waits for you). Triage
  only ever calls Plex's own Fix Match, checks the result, and keeps the previous match for the undo.
- **Webhooks**: copy the Radarr and Sonarr addresses into each app (Settings › Connect › Webhook,
  *On Import* and *On Upgrade*). Without them Triage reads the import history at each poll.
- **Frames from the file** (10 by default, 0 to turn off): a problem's page shows still images
  spread over the file, to see which title it really is. ffmpeg (in the image) reads them straight
  from the file Plex serves, a few hundred kilobytes each, with the token in a header; a series
  shows its first episode. They are kept on disk and removed after a week unseen.

The **media sheet** is the same block on a movie's page and on a Plex problem's page: TMDB's
sheet (poster, overview, stills, the cast with their photos), Wikipedia's opening, and the file's
frames right above the stills to compare them. On a Plex problem it shows the title the decision
line points at, or the other one in a tap; on a movie's page the frames appear once Plex has the
file. The decision line starts on the wrong side (Radarr's title or Plex's), goes toward the title it
should take, then **Search…** (another title from TMDB, shown in the media sheet before it is
applied); **Do nothing** is on the left.

**Fix Radarr** replaces a wrong title in Radarr by the right one (Radarr cannot change a movie's
title in place): both titles are looked up first and nothing is touched if the right one is
already in Radarr; then the entry is removed keeping every file (no import exclusion), the right
title added on the same folder with the same profile and tags, without a release search, and the
folder read again. It counts only when Radarr holds the file under the right title; otherwise the
previous title is put back. Undoable from the check's page. A searched title goes to both Plex
and Radarr. The movie's Radarr history is not kept (a new entry).

**Another title's poster**: Plex sometimes shows the poster file Radarr wrote in the folder for a
wrong title. Triage compares Plex's poster with both titles' TMDB posters (image fingerprint) and
reports it, or, in the *Fix* poster mode, selects Plex's own poster for the title (only when
Plex's match is right; history, undo, never twice).

A wrong match only says that Radarr/Sonarr and Plex point to different titles; it does not say
which one is right. Each wrong match therefore shows both sides side by side (posters, runtimes,
files, overviews) and says which side is wrong. Plex guesses titles from folder and file names,
while Radarr/Sonarr hold the id of the title that was asked for, so Plex is the wrong side unless
the file itself speaks against Radarr/Sonarr: its real length against each title's official
runtime, the title and year in its name (Radarr's original and alternative titles count as its
own). The folder name is shown but not weighed, since Radarr/Sonarr name folders after their own
title. When Radarr/Sonarr seem to hold the wrong title (an old match to a short film of the same
name, a file of another year's film), Triage never fixes Plex automatically and asks you to fix it
in Radarr/Sonarr instead. The same evidence tells, when Plex merged the file of a folder into
another title's item, whether that file is really the other title (Radarr imported the wrong file)
or whether Plex should split the item. Triage never writes to Radarr/Sonarr itself. The list says
what to do for each one (*Fix in Plex*, *Fix in Radarr*, *Split in Plex*), and each check opens on
its own page: both sides, why, what to do, and what was compared. Titles Plex has not picked up
yet are counted but not listed: Triage looks at them again each day.

With Seerr on Plex, a request that is available without its "Play on Plex" link means Plex has no
item with that id: Triage checks those titles each hour without a whole scan, shows the link on
each check, and counts a requested title as evidence for Radarr/Sonarr.

*Matching › To settle* lists what was found on arrival; *Matching › Check* compares a whole Radarr
or Sonarr root folder with Plex (it changes nothing by itself) and tells you when the folder names
lack the `{tmdb-…}` / `{tvdb-…}` id that lets Plex match for sure. Plex corrections appear in
*Activity › History* (filter *Matching*).

| Matching › To settle | A wrong match: which side is wrong, and the fix |
|---|---|
| ![Plex matches to settle](docs/images/plex.png) | ![Fix a wrong match](docs/images/plex-fix.png) |

## Configuration

| Variable | Default | |
|---|---|---|
| `PUID` / `PGID` | root | user Triage runs as; `/config` is handed over to it |
| `UMASK` | — | e.g. `002` |
| `TZ` | UTC | time zone |
| `TRIAGE_PORT` | `9393` | port |
| `TRIAGE_LOG_LEVEL` | `INFO` | JSON logs on stdout |
| `TRIAGE_DEMO` | — | `1` for the built-in demo library |

Everything else is set in the web interface and stored in `/config/triage.db` (SQLite). Secrets never
leave the server.

## Development

```bash
# backend (Python 3.12, uv)
cd backend && uv sync
uv run triage serve --reload                 # http://localhost:9393
uv run ruff check . && uv run mypy && uv run pytest

# frontend (Node 22)
cd frontend && npm ci
npm run dev                                  # http://localhost:5173, proxies /api to :9393
npm run lint && npm run typecheck && npm test
npm run e2e                                  # Playwright at 360 px and 1280 px, with axe
```

Releases: write the `# vX.Y.Z` notes at the top of `GITHUB_RELEASES.md`, commit, then `npm run release:full`
(tag + GitLab pipeline: validate, test, build, Docker Hub, GitHub mirror, GitLab and GitHub releases).
`npm run release` stops at GitLab; `npm run release:full` run afterwards publishes that same version
(no new one), and publishing a tag again keeps its GitLab release and updates its GitHub one.
`npm run release:dry` shows what would happen.

The design lives in `specs/001-movie-triage-mvp/` (specification, plan, data model, API contracts)
and `.specify/memory/constitution.md` (the principles every change follows).

## License

MIT
