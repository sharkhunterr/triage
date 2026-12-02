<!--
SYNC IMPACT REPORT
==================
Version change: 1.3.0 → 2.0.0 (2026-12-02)
Bump rationale: MAJOR — a non-negotiable rule is redefined (GitLab #49). "Triage MUST NEVER
remove an item from Radarr" now has one exception: replacing a wrong title by the right one on the
same folder (Radarr cannot change a movie's title in place). Files and folder are kept, no import
exclusion, no release search; only on the user's explicit action; verified (Radarr takes the file
back under the right title), the previous title put back otherwise; traceable and undoable (the
reverse replacement). Nothing changes for Sonarr.

Modified principles:
  I.    Human Authority & Safe Automation — Radarr: a movie's root folder AND the replacement of
        a wrong title, under the guarantees above.
Added sections: none. Removed sections: none.

Templates requiring updates:
  ✅ .specify/templates/plan-template.md, spec-template.md, tasks-template.md, CLAUDE.md —
     reviewed; gate I reads "allowed changes", which now lists the replacement; no change needed.

Deferred items / TODOs: None.

Previous report (1.3.0, 2026-12-02):
Version change: 1.2.0 → 1.3.0 (2026-12-02)
Bump rationale: MINOR — guidance materially expanded (GitLab #48). Besides an item's match and a
split, Triage MAY select which poster Plex shows, among the posters Plex itself offers, when Plex
shows another title's poster (typically the poster file Radarr wrote for a wrong title). Same
guarantees: traceable, reversible (the previous poster selected again), automatic only in the
poster "fix" mode, when the detection is clear and Plex's match is the right one; never by scans,
never again automatically after an undo; never a file (the poster file stays).

Modified principles:
  I.    Human Authority & Safe Automation — allowed Plex changes now also include "the poster
        Plex shows, chosen among its own".
Added sections: none. Removed sections: none.

Templates requiring updates:
  ✅ .specify/templates/plan-template.md, spec-template.md, tasks-template.md, CLAUDE.md —
     reviewed; the gate I wording ("Plex changes") covers it; no change required.

Deferred items / TODOs: None.

Previous report (1.2.0, 2026-12-02):
Version change: 1.1.0 → 1.2.0 (2026-12-02)
Bump rationale: MINOR — guidance materially expanded (GitLab #43). Besides an item's match, Triage
MAY split a Plex item that wrongly merged two titles, each in its own Radarr/Sonarr folder, under
the same guarantees as match changes; undone by merging the parts back. Never automatic.

Modified principles:
  I.    Human Authority & Safe Automation — allowed Plex changes are "an item's match" AND "the
        split of an item that merged two titles"; a split is traceable, reversible (merge back),
        and only ever on the user's explicit action.
Added sections: none. Removed sections: none.

Templates requiring updates:
  ✅ .specify/templates/plan-template.md — reviewed; the gate I wording ("Plex match changes")
     covers splits as Plex changes; no change required.
  ✅ .specify/templates/spec-template.md, tasks-template.md, CLAUDE.md — reviewed; no change.

Deferred items / TODOs: None.

Previous report (1.1.0, 2026-11-29):
Version change: 1.0.0 → 1.1.0 (2026-11-29)
Bump rationale: MINOR — guidance materially expanded for feature 002 (Plex match check, GitLab
#35). Triage now reads Sonarr and Plex and MAY change one more thing, an item's Plex match,
under the same guarantees as moves. No principle removed or redefined incompatibly.

Modified principles:
  I.    Human Authority & Safe Automation — allowed changes are now "a movie's root folder in
        Radarr" AND "an item's match in Plex"; Plex match changes traceable, reversible,
        automatic only when certain and only in the automatic correction mode, never by scans,
        never re-applied automatically after an undo; nothing in Sonarr or the request portal.
  V.    Source of Truth — Sonarr owns series, Plex owns its libraries and matches.
  VI.   Resilience — Sonarr and Plex added; outages must not cause false problem reports.
  VII.  Security — Sonarr key and Plex token are secrets; Plex match changes authorized
        server-side.
  VIII. Test-First — Sonarr and Plex behind adapters with fakes.
Added sections: none (preamble paragraph on the match check; Technology Constraints lists the
Sonarr and Plex integrations).
Removed sections: none.

Templates requiring updates:
  ✅ .specify/templates/plan-template.md — Constitution Check gates I, V, VI and VII extended to
     Plex match changes, Sonarr and Plex.
  ✅ .specify/templates/spec-template.md — reviewed; no change required.
  ✅ .specify/templates/tasks-template.md — reviewed; no change required.
  ✅ CLAUDE.md — reviewed; Git and language rules unchanged.

Deferred items / TODOs: None.

Previous report (1.0.0, 2026-11-08):
Version change: (unfilled template) → 1.0.0
Bump rationale: Initial ratification. The previous file was the unpopulated Spec Kit
template (all [PLACEHOLDER] tokens). This is the first concrete constitution for Triage,
so it is adopted at 1.0.0.

Principles (all added — 11 total):
  I.    Human Authority & Safe Automation
  II.   Configurable Categories
  III.  Explainable Decisions
  IV.   Rules First, AI Second
  V.    Source of Truth
  VI.   Resilience & Degraded Mode
  VII.  Security
  VIII. Test-First & Quality
  IX.   UX & Accessibility
  X.    Observability
  XI.   Simplicity

Added sections: Core Principles (I–XI); Technology Constraints; Development Workflow;
Governance.
Removed sections: None (template placeholders replaced).

Templates requiring updates:
  ✅ .specify/templates/plan-template.md — Constitution Check gates made concrete.
  ✅ .specify/templates/spec-template.md — reviewed; its mandatory sections (user stories,
     functional requirements, success criteria, edge cases) already fit; no change required.
  ✅ .specify/templates/tasks-template.md — reviewed; test-first ordering and polish phase
     cover principles VIII and X; no structural change required.
  ✅ CLAUDE.md (project root) — reviewed; Git and language rules match the Development
     Workflow section.

Deferred items / TODOs: None.
-->

# Triage Constitution

Triage is a self-hosted service that sorts newly requested movies into the right Radarr
library. Requests made by non-admin users in Overseerr/Jellyseerr land in an *intake* root
folder (for example `Nouveaux/Non Triés`); Triage reads each new movie's metadata, applies
the user's own categories (for example *Films* and *Dessins Animés*), asks a local AI when
the metadata alone is not conclusive, and either moves the movie to the matching root folder
or holds it in the intake folder and notifies the user.

Triage also checks that Plex matched each newly added movie (Radarr) or series (Sonarr) to the
title that was requested and downloaded, lists the wrong matches, and — within the limits of
Principle I — corrects them. Movie sorting stays movies-only; the match check covers movies and
series.

This Constitution defines the non-negotiable principles that every specification, plan,
task, and implementation MUST obey. It governs **how** Triage is built; **what** it does is
defined by the feature specifications under `specs/`.

## Core Principles

### I. Human Authority & Safe Automation

Triage automates the obvious and leaves the doubtful to a human.

- A movie MUST NOT be moved unless the decision reaches the configured confidence threshold.
- A movie below the threshold MUST stay in the intake folder, be marked as awaiting review,
  and the user MUST be notified.
- Triage MUST NEVER delete, move, rename, or re-import media files itself, and MUST NEVER
  remove an item from Sonarr, nor from Radarr except to replace a wrong title by the right one.
  It MAY change exactly these things: in Radarr, a movie's root folder (and the file move Radarr
  performs for it) and the replacement of a wrong title by the right one on the same folder; and
  how Plex presents the files — the
  match of an item (which title Plex associates with the files), the split of an item that
  wrongly merged two titles each in its own Radarr/Sonarr folder, and which poster Plex shows,
  chosen among the posters Plex itself offers, when it shows another title's. It MUST NOT change
  anything in Sonarr or in the request portal.
- Every move and every Plex change MUST be traceable (previous state, new state, actor, date)
  and MUST be reversible from the interface (move back or to another category; put back the
  previous Plex match; merge the parts of a split back; select the previous poster again; put the
  previous title back in Radarr).
- A Plex split MUST only ever follow the user's explicit action, never an automatic mode.
- A Radarr replacement MUST only ever follow the user's explicit action. It MUST keep the files
  and the folder (no file deleted, no import exclusion), MUST NOT search for a release, MUST be
  verified (Radarr holds the file again under the right title) and otherwise MUST put the
  previous title back; it is undone by the reverse replacement.
- A Plex poster MAY be selected automatically only if the user chose the poster "fix" mode, the
  poster shown is clearly another title's, and Plex's match is the right one; otherwise it is
  only reported.
- A Plex match MAY be changed automatically only when the target is certain — the same external
  identifier on both sides — and only if the user chose the automatic correction mode; otherwise
  only on the user's explicit action. Scans MUST NEVER change anything by themselves.
- An item whose automatic change the user undid MUST NOT be changed automatically again.
- A manual decision by the user MUST always take precedence over an automatic one.

*Rationale: a wrong move or a wrong correction is worse than none — the user then has to notice
it and fix it by hand, which is exactly the chore Triage exists to remove.*

### II. Configurable Categories

Triage MUST NOT hard-code any taxonomy.

- Categories (name, Radarr root folder, description for the AI, metadata rules) MUST be user
  configuration, editable from the interface.
- The intake folder(s) to watch MUST be configurable.
- "Films vs. animation" MUST ship only as an optional preset; any other split (documentaries,
  kids, concerts, languages…) MUST be expressible without code changes.
- Changing a category MUST NOT rewrite past decisions: history keeps the category definition
  in force when the decision was made.

*Rationale: the user's need is animation today and something else tomorrow; a generic rule
engine is the product, the animation split is one configuration of it.*

### III. Explainable Decisions

Every decision MUST be understandable without reading logs.

- A decision MUST record: the signals observed (genres, keywords, companies, certification,
  language…), the weight each contributed, the AI verdict and its stated reasoning when the
  AI was consulted, the final confidence, and the outcome (moved, held, overridden).
- The interface and the doubt notification MUST show why a movie was held, so the user can
  decide in one look.
- Facts from metadata and inferences from the AI MUST be distinguishable in what is shown.

*Rationale: the user only trusts automation they can check; a held movie with no reason is a
dead end.*

### IV. Rules First, AI Second

Deterministic rules decide; the AI helps where rules are not conclusive.

- Metadata rules MUST be evaluated first and MUST give the same result for the same inputs.
- The local AI (Ollama) MAY arbitrate between categories or add a weighted signal; it MUST
  NOT override a rule configured as decisive.
- When the AI is disabled, unavailable, too slow, or returns an unusable answer, Triage MUST
  fall back to the rules alone; if they are not conclusive, the movie MUST be held — never
  moved on a guess, never left blocking the queue.
- No cloud AI MAY be called unless the user explicitly configures one.

*Rationale: rules are predictable and testable; the AI is valuable for the ambiguous cases
(adult animation, live action mixed with animation) but must never become a single point of
failure or a source of silent wrong moves.*

### V. Source of Truth

- Radarr owns movies, files, and root folders; Sonarr owns series; TMDB owns metadata; Plex owns
  its libraries and matches. The match check compares them and never replaces them.
- Triage MUST store only its own settings, decisions, history, and pending reviews.
- Processing MUST be idempotent and restart-safe: re-reading the same movie MUST NOT produce
  a second move or a duplicate notification.
- A movie that is no longer in an intake folder (moved by a human or another tool) MUST be
  left untouched.

*Rationale: Radarr is the system of record; Triage is a decision layer on top of it and must
never fight a human or another tool over where a movie lives.*

### VI. Resilience & Degraded Mode

- An outage or slow response of Radarr, Sonarr, Plex, TMDB, Ollama, or the mail server MUST NOT
  cause a wrong move, a wrong Plex match change, or a false problem report (checks wait instead).
- Failed operations MUST be retried with backoff, and permanently failing items MUST surface
  in the interface instead of being dropped.
- The health of each dependency MUST be visible in the interface, distinct from the state of
  the work queue.

*Rationale: a home lab has services that restart; the queue must pick up where it left off.*

### VII. Security

- The interface MUST require authentication, even on a LAN.
- Secrets (Radarr and Sonarr API keys, Plex token, TMDB key, SMTP password, signing key) MUST
  stay server-side and
  MUST NEVER be sent to the browser; settings screens show whether a secret is set, not its
  value.
- One-click decision links in emails MUST be signed, single-use, and expiring.
- Every action that moves a movie or changes a Plex match MUST be authorized server-side.

*Rationale: Triage holds keys able to move a whole library and rewrite a media server's matches;
it must not leak them or let an unauthenticated request use them.*

### VIII. Test-First & Quality

- Acceptance criteria MUST be verifiable by automated tests; a criterion that cannot be
  tested is incomplete and MUST be revised before implementation.
- Every external service (Radarr, Sonarr, Plex, TMDB, Ollama, SMTP, Overseerr) MUST sit behind
  an adapter
  with a fake used in tests; no test MAY depend on a live external service.
- Tests MUST cover nominal decisions, ambiguity, dependency outages, idempotency, and
  authorization.
- Code MUST pass ruff, mypy (strict) and Biome before it is merged.

*Rationale: Triage moves real libraries; its decision engine and its failure paths must be
proven before they run on a user's media.*

### IX. UX & Accessibility

- The interface MUST be modern and simple, and MUST be equally complete on a smartphone and
  on a desktop — mobile is not a reduced subset.
- The interface MUST be available in English and French.
- It MUST be usable with keyboard and touch, honor reduced motion, and keep sufficient
  contrast in light and dark themes.
- No state MAY be a dead end: an empty list explains what will appear there, an error says
  what to do next.

*Rationale: reviewing a held movie is a ten-second task done from a phone; anything harder
defeats the purpose.*

### X. Observability

- Logs MUST be structured (JSON) and correlate each line with the movie being processed.
- Decision history MUST be kept and searchable in the interface.
- A status page MUST show dependency health, queue state, and the last processing run.

*Rationale: when a movie lands in the wrong place, the user must find out why in the
interface, not in a container's log.*

### XI. Simplicity

- Triage MUST ship as a single Docker image with SQLite storage; no external database,
  message queue, or cache MAY be required.
- A technology, abstraction, or dependency MUST NOT be added unless a requirement needs it.
- Each concern MUST have one implementation; parallel mechanisms MUST NOT be introduced.

*Rationale: Triage does one job for one household; its footprint and its maintenance must
stay proportional to that.*

## Technology Constraints

Aligned with Portalab's stack, scaled down to a single-service app.

- **Backend**: Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2 (async) with aiosqlite,
  Alembic migrations, httpx for every outbound call, uv for dependencies, ruff and mypy
  (strict).
- **Frontend**: TypeScript 5.9, React 19, Vite 7, TanStack Query, React Router, Radix UI and
  Tailwind 4 on CSS-variable design tokens, lucide-react icons, Biome; Vitest for unit tests,
  Playwright with axe for end-to-end and accessibility checks.
- **Integrations**: Radarr API v3 (root folders, movie editor), TMDB API v3, Ollama HTTP API,
  SMTP for email; Overseerr/Jellyseerr is optional (webhook) — Radarr remains the source of
  what is in the intake folder. For the match check: Sonarr API v3 (series, root folders) and
  the Plex Media Server HTTP API (libraries, items and their external identifiers, match
  changes); both optional.
- **Delivery**: one Docker image serving the API and the built frontend, running as
  `PUID`/`PGID`; GitLab CI with validate, test, build, and publish stages; images published
  to Docker Hub.
- Deviations from this stack MUST be justified in the plan's Complexity Tracking section.

## Development Workflow

- Bugs, features, and ideas are tracked as issues on the local GitLab
  (http://192.168.1.60/root/triage); work references its issue.
- Commits follow Conventional Commits and use the repository owner's Git identity.
- Commits, merge requests, and code MUST NOT contain a "Co-Authored-By" line or any mention
  of Claude, Claude Code, or Anthropic.
- Nothing is pushed, force-pushed, tagged, or released without an explicit request.
- README, release notes, and the Docker Hub page are written in English; each release adds a
  `# vX.Y.Z` block at the top of `GITHUB_RELEASES.md`.
- Features follow the Spec Kit flow: specify → clarify → plan → tasks → implement, each on
  its own numbered branch.

## Governance

This Constitution is the authoritative reference for Triage's development principles. It
governs specifications, plans, tasks, and implementations.

**Authority and precedence.**
- Specifications MUST comply with this Constitution.
- Plans MUST check their design against every principle in the Constitution Check gate and
  MUST record any deviation, with its justification, in Complexity Tracking.
- Implementations MUST comply with their specification and this Constitution.

**Amendment procedure.**
- Any change to a principle MUST be documented, versioned, and reflected in the Sync Impact
  Report at the top of this file.
- Amendments MUST be propagated to the dependent templates (`plan-template.md`,
  `spec-template.md`, `tasks-template.md`) and to `CLAUDE.md` when they affect them.

**Versioning policy (semantic).**
- MAJOR: a principle is removed or redefined in a backward-incompatible way.
- MINOR: a principle or section is added, or guidance is materially expanded.
- PATCH: clarifications, wording, or non-semantic refinements.

**Compliance review.**
- Every specification and plan review MUST verify compliance with the applicable principles.
- Complexity or deviation MUST be justified in writing, or the change MUST be simplified.

**Version**: 2.0.0 | **Ratified**: 2026-11-08 | **Last Amended**: 2026-12-02
