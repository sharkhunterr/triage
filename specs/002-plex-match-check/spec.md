# Feature Specification: Plex match check — catch movies and series Plex matched to the wrong title

**Feature Branch**: `002-plex-match-check`
**Created**: 2026-11-29
**Status**: Draft
**Input**: User description: "Plex sometimes matches a newly added movie or series to the wrong
title: the item a household member requested in Overseerr/Jellyseerr, that Radarr (movies) or
Sonarr (series) downloaded, shows up in Plex as another movie or show, and nobody notices until
opening Plex. Add a Plex match check for movies and series: compare the request, the Radarr/Sonarr
item and the Plex item that holds its files; check on every addition and through an owner-started
folder scan; a correction mode chosen in the settings (report only, report and fix on click, fix
automatically when certain); traceable and reversible corrections; path mapping between Plex and
Radarr/Sonarr; suggest the folder-naming hints Plex uses for matching. GitLab issue #35."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A wrong Plex match on a new arrival is caught and shown to me (Priority: P1)

A household member requests "Dune" (2021). Radarr downloads it and imports the file; Plex picks
it up but matches it to "Dune" (1984). A few minutes after the import, Triage compares the
request, the Radarr movie and the Plex item that holds the file, sees that Plex points to another
title, and lists the movie in a new "Plex" tab ("Correspondances Plex") with what was expected,
what Plex shows, and a link to the item in Plex. The same happens for a series downloaded by
Sonarr ("The Office" US matched to "The Office" UK).

**Why this priority**: this is the problem the feature exists for; with only this story the
owner no longer discovers wrong matches by chance.

**Independent Test**: import a movie whose Plex item is deliberately matched to another title;
check that within the waiting window it appears in the Plex tab as "wrong match" with the
expected and actual titles; repeat with a correctly matched movie and check it is recorded as
correct and does not appear among the problems.

**Acceptance Scenarios**:

1. **Given** Plex and Radarr are connected, **When** Radarr imports a movie and Plex holds its
   file under another title, **Then** the movie appears in the Plex tab as "wrong match", with
   the expected title (from Radarr, and from the request when there is one), the title Plex shows,
   and a link that opens the item in Plex.
2. **Given** the same setup, **When** Plex holds the file under the right title, **Then** the
   check is recorded as correct and nothing is added to the list of problems.
3. **Given** Sonarr is connected, **When** Sonarr imports an episode of a series and Plex holds
   the series folder under another show, **Then** the series appears in the Plex tab as
   "wrong match", once per series (not once per episode).
4. **Given** Plex has not yet picked up an imported file, **When** the check runs, **Then** it
   waits and checks again until the item shows up or the waiting window ends; at the end of the
   window the item is listed as "not in Plex yet".
5. **Given** a movie was requested in the request portal, **When** the Radarr movie itself is not
   the requested title, **Then** the item is listed as "Radarr does not match the request",
   distinct from a Plex problem.

---

### User Story 2 - I fix a wrong match from Triage in one tap (Priority: P1)

The owner opens the Plex tab, sees "Dune (1984)" where "Dune (2021)" was expected, and taps
"Corriger dans Plex". Plex now shows the right title; the item leaves the list of problems, and
the history keeps what Plex showed before so the change can be undone.

**Why this priority**: listing problems without a way to settle them would push the owner back
to Plex for every item; a one-tap correction is what makes the tab worth opening.

**Independent Test**: with the correction mode set to "report and fix on click", take a listed
wrong match, apply the correction, and check that Plex now shows the expected title, that the
history records before and after, and that undoing restores the previous match.

**Acceptance Scenarios**:

1. **Given** correction mode "report and fix on click" and a listed wrong match whose expected
   title is known by its external identifier, **When** the owner taps "fix", **Then** Plex is
   matched to the expected title, the item is re-checked, shown as correct, and the history
   records the previous and new match.
2. **Given** a correction made by Triage, **When** the owner taps "undo", **Then** Plex is matched
   back to the previous title and the history records the undo.
3. **Given** correction mode "report only", **When** the owner opens a wrong match, **Then** no fix
   action is offered; only the link to the item in Plex and the expected title are shown.
4. **Given** Plex refuses the correction or cannot find the expected title, **When** the owner taps
   "fix", **Then** nothing is changed, the item stays listed, and the reason is shown.
5. **Given** the owner fixed the item in Plex themselves, **When** the item is re-checked (on demand
   or at the next check), **Then** it is shown as correct and leaves the list of problems.

---

### User Story 3 - I scan a whole library for existing wrong matches (Priority: P2)

Wrong matches already sit in the libraries. The owner starts a Plex match scan on a Radarr root
folder or a Sonarr root folder (for example "Films" or "Séries"). Triage checks every movie or
series in it, shows progress, and ends with a list grouped by outcome: wrong matches, unmatched,
not in Plex, merged, split, correct (count only).

**Why this priority**: the backlog matters, but new arrivals (Story 1) are the daily source of
problems; a scan is run once, then occasionally.

**Independent Test**: start a scan on a folder containing a known wrong match, a correct movie and
a movie absent from Plex; check the progress, the cancel action, and that each ends up in the
expected group.

**Acceptance Scenarios**:

1. **Given** a chosen root folder, **When** the owner starts a Plex match scan, **Then** every
   movie or series in that folder is checked in the background with visible progress, and the scan
   can be cancelled.
2. **Given** a finished scan, **When** the owner opens it, **Then** results are grouped by outcome,
   each problem showing the expected title, what Plex shows, and the available actions for the
   current correction mode.
3. **Given** a scan, **When** correction mode is "report only" or "report and fix on click",
   **Then** the scan itself changes nothing in Plex.
4. **Given** correction mode "fix automatically", **When** a scan finds wrong matches, **Then** it
   still only proposes them; scan corrections are applied by the owner (one item, or all certain
   ones at once).

---

### User Story 4 - Certain wrong matches are fixed without me (Priority: P2)

With the correction mode set to "fix automatically", a new arrival matched to the wrong title is
corrected by Triage as soon as it is detected, provided the right title is certain (Radarr or
Sonarr gives its exact external identifier and Plex knows that title). The dashboard and the
history show what was corrected; uncertain cases stay in the list for the owner.

**Why this priority**: it removes the last manual step for the common case, but only once the
owner trusts the check; it builds on Stories 1 and 2.

**Independent Test**: set the mode to automatic, import a movie that Plex matches to the wrong
title, and check that it is corrected without action, recorded in the history with undo, while a
case without a certain target stays listed.

**Acceptance Scenarios**:

1. **Given** mode "fix automatically" and a new arrival whose expected title is certain, **When**
   the check finds a wrong match, **Then** Plex is corrected, the item is re-checked, and the
   history records the automatic correction with an undo action.
2. **Given** the same mode, **When** the expected title is not certain (no external identifier, or
   Plex does not know it), **Then** nothing is changed and the item is listed for the owner.
3. **Given** the owner undid an automatic correction, **When** the same item is checked again,
   **Then** Triage does not correct it automatically a second time; it stays listed for the owner.

---

### User Story 5 - I connect Plex and Sonarr and map their paths (Priority: P2)

In the settings the owner enters the Plex address and token, the Sonarr address and API key,
chooses which Plex libraries to watch, and maps paths when Plex and Radarr/Sonarr see the same
folders under different names (for example Plex "/data/movies" ↔ Radarr "/movies"). The status
page shows Plex and Sonarr health beside the existing services.

**Why this priority**: required for every other story, but small and familiar (same pattern as
the existing connections).

**Independent Test**: enter valid and invalid connections and check the test results; set a path
mapping and check that a movie's folder is found in Plex through it.

**Acceptance Scenarios**:

1. **Given** the settings page, **When** the owner enters a Plex address and token and tests it,
   **Then** the result says whether Plex answered and lists its movie and series libraries.
2. **Given** the same for Sonarr, **When** tested, **Then** the result says whether Sonarr answered
   and lists its root folders.
3. **Given** Plex and Radarr see a library under different paths, **When** the owner adds a path
   mapping, **Then** items in that library are found in Plex, and a preview shows one example
   folder translated both ways.
4. **Given** no path mapping and different paths, **When** a check cannot find any Plex item for a
   folder, **Then** the outcome says "folder not found in Plex — check the path mapping" rather
   than "not in Plex yet".
5. **Given** Plex or Sonarr becomes unreachable, **When** the status page is opened, **Then** the
   service is shown in error and pending checks wait instead of reporting false problems.

---

### User Story 6 - Triage tells me how to prevent wrong matches (Priority: P3)

Plex matches more reliably when movie and series folders carry the external identifier in their
name (for example "Dune (2021) {tmdb-438631}"). Triage checks the Radarr and Sonarr folder naming
settings and, when the identifier is missing, shows a tip on the status page explaining what to
change and why.

**Why this priority**: prevention reduces the problem at its source, but it is advice, not a
feature the owner depends on.

**Independent Test**: connect a Radarr whose folder format lacks the identifier and check that the
tip appears; change the format and check that it disappears.

**Acceptance Scenarios**:

1. **Given** a Radarr or Sonarr whose folder naming does not include the external identifier,
   **When** the status page is opened, **Then** a tip explains the change and its effect.
2. **Given** the identifier is included, **When** the status page is opened, **Then** no tip is
   shown.

---

### Edge Cases

- **Several Plex items in one folder** (split): a movie folder holding two Plex items (an extra
  file matched as another movie, or a movie split into two entries) is reported as "split", with
  both items; no automatic correction.
- **One Plex item spanning two folders** (merged): Plex grouped two Radarr movies (often same title,
  different years) into one item; reported as "merged" for both movies; no automatic correction.
- **Unmatched in Plex**: Plex holds the files but could not identify them; reported as
  "unmatched", with a fix action when the expected title is certain.
- **Same title, different year or region** (remakes, US/UK series): only external identifiers
  decide; titles and years are shown to the owner but never used to declare a match correct.
- **Plex item carries no external identifier of the expected kind** (for example only an IMDb id
  while Radarr gives TMDB): any identifier both sides share decides; if none is shared, the
  outcome is "cannot verify", not a problem.
- **Request portal not connected, or item added without a request**: the chain starts at
  Radarr/Sonarr; the request comparison is simply skipped.
- **Series with episodes in several seasons folders**: the series is checked once, from the series
  folder; one listed problem per series.
- **Plex library not watched** (excluded in the settings): its items are reported as "not in a
  watched Plex library", never as wrong matches.
- **File deleted or movie removed from Radarr/Sonarr after the check**: the listed item is closed
  as "no longer present" on the next re-check.
- **The owner changes the Plex match by hand while an automatic correction is pending**: the manual
  state wins; Triage re-checks before changing anything.
- **Plex scan takes longer than the waiting window** (large libraries, slow disks): the item is
  listed as "not in Plex yet" and checked again later; it leaves the list by itself once Plex has it.
- **Many arrivals at once** (season packs, bulk imports): checks are grouped so that Plex and the
  managers are not flooded; one check per movie or series, not per file.

## Requirements *(mandatory)*

### Functional Requirements

**Connections and settings**

- **FR-001**: The owner MUST be able to connect a Plex server (address and access token) and a
  Sonarr server (address and API key), test each connection, and see each service's health on the
  status page beside the existing services. Both connections are optional; the match check only
  covers what is connected.
- **FR-002**: The owner MUST be able to choose which Plex libraries the check uses (movie and series
  libraries are listed after a successful connection test).
- **FR-003**: The owner MUST be able to define path mappings between the paths Plex reports and the
  paths Radarr or Sonarr report (prefix to prefix), with a preview that translates one example
  folder; the check MUST apply them before comparing folders.
- **FR-004**: The owner MUST be able to choose the correction mode: **report only**, **report and
  fix on click** (default), or **fix automatically when certain**. The mode applies to new
  arrivals; scans follow FR-016.
- **FR-005**: The owner MUST be able to turn the match check on or off independently of the movie
  sorting; turning it off stops new checks without deleting existing results.

**What is compared**

- **FR-006**: For each movie or series checked, the system MUST build the chain: the request
  portal's request (requested identifier and title) when one exists, the Radarr movie or Sonarr
  series (external identifiers, title, year, folder), and every Plex item whose files lie in that
  folder (after path mapping), with the external identifiers Plex attached to it.
- **FR-007**: A Plex item MUST be considered correctly matched only when it shares at least one
  external identifier with the Radarr/Sonarr item (TMDB or IMDb for movies; TVDB, TMDB or IMDb for
  series). Titles and years MUST NOT be enough to declare a match correct.
- **FR-008**: Each check MUST end in exactly one outcome per item: **correct**; **wrong match**
  (the Plex item identifies another title); **unmatched** (Plex holds the files without identifying
  them); **not in Plex yet** (no Plex item for the folder after the waiting window); **folder not
  found in Plex** (the folder lies outside every watched library after path mapping); **merged**
  (one Plex item covers several Radarr/Sonarr folders); **split** (one folder, several Plex items);
  **cannot verify** (no external identifier in common to compare); and, independently,
  **manager does not match the request** when the Radarr/Sonarr item is not the requested title.
- **FR-009**: Every outcome MUST record the facts used: the identifiers and titles at each step of
  the chain, the folder compared, and the date of the check.

**When checks run**

- **FR-010**: The system MUST check a movie or series after each import reported by Radarr or Sonarr
  (import notification, with periodic polling of recent imports as a fallback when notifications
  are not configured).
- **FR-011**: After an import, the system MUST wait for Plex to pick up the files, re-checking at
  increasing intervals within a configurable waiting window (default 2 hours); items still absent
  at the end are listed as "not in Plex yet" and re-checked periodically until they appear or are
  closed.
- **FR-012**: The owner MUST be able to re-check any listed item on demand.
- **FR-013**: A movie or series MUST be checked once per import burst (several files of the same
  item imported close together count as one check), and checks MUST be paced so that Plex and the
  managers stay responsive.

**The Plex tab**

- **FR-014**: The interface MUST provide a Plex tab listing open problems first (wrong match,
  unmatched, merged, split, manager does not match the request), then items waiting for Plex,
  each with the expected title, what Plex shows, the outcome, the date, a link opening the item in
  Plex, and the actions allowed by the current correction mode; correct items are counted, not
  listed. The list MUST be filterable by outcome and by movies/series and paginated like the
  review queue.
- **FR-015**: The dashboard MUST show the number of open Plex problems with one tap to the tab.

**Scans**

- **FR-016**: The owner MUST be able to start a Plex match scan of a Radarr or Sonarr root folder.
  A scan MUST run in the background with visible progress, MUST be cancellable, MUST group its
  results by outcome, and MUST NOT change anything in Plex by itself in any correction mode; the
  owner MAY then fix one item or all items whose target is certain.

**Corrections**

- **FR-017**: A correction MUST match the Plex item to the expected title identified by its
  external identifier. When Plex cannot find that exact title, nothing MUST be changed and the
  reason MUST be shown.
- **FR-018**: In "report and fix on click", a correction MUST only happen after the owner's
  explicit action on that item (or on an explicit "fix all certain" action in a scan).
- **FR-019**: In "fix automatically", the system MUST correct a new arrival only when the target is
  certain (exact external identifier from Radarr/Sonarr, found as such by Plex) and the outcome is
  "wrong match" or "unmatched"; "merged", "split", "cannot verify" and request mismatches MUST
  never be corrected automatically.
- **FR-020**: After every correction the system MUST re-check the item and record the result; a
  correction that does not lead to "correct" MUST be reported as failed.
- **FR-021**: Every correction (manual or automatic) and every undo MUST be recorded in the history
  with the item, the previous Plex match, the new one, the actor (owner or Triage), and the date.
- **FR-022**: The owner MUST be able to undo any correction made by Triage, restoring the previous
  Plex match. An item whose automatic correction was undone MUST NOT be corrected automatically
  again.
- **FR-023**: The system MUST NOT delete, move, rename or re-import files, and MUST NOT change
  anything in Plex other than an item's match; it MUST NOT change anything in Radarr, Sonarr or the
  request portal for this feature.

**Prevention**

- **FR-024**: The status page MUST show a tip when the Radarr or Sonarr folder naming does not
  include the external identifier hint Plex uses for matching, explaining the change and its
  benefit; the tip disappears once the identifier is present.

**Cross-cutting**

- **FR-025**: Every new screen MUST be fully usable on a smartphone and on a desktop, in English and
  French, light and dark, following the existing interface conventions.
- **FR-026**: Secrets (Plex token, Sonarr API key) MUST be stored server-side only and never
  displayed back in full.
- **FR-027**: Failed calls to Plex or Sonarr MUST be retried with increasing delay; while a service
  is unreachable, checks MUST wait instead of producing problem outcomes.

### Key Entities

- **Match check**: one comparison for one movie or series — what triggered it (import, scan,
  re-check), the chain (request, manager item, Plex items with their identifiers), the outcome,
  the facts used, the date, and for open problems their state (open, fixed, closed, ignored).
- **Plex correction**: a change of an item's Plex match — previous match, new match, actor
  (owner or automatic), date, result of the re-check, undo state.
- **Plex match scan**: an owner-started check of one Radarr or Sonarr root folder — folder, start
  and end time, progress, state (running, done, cancelled), and one match check per item.
- **Path mapping**: a pair of path prefixes translating Plex paths to Radarr/Sonarr paths and back.
- **Settings (additions)**: Plex and Sonarr connections, watched Plex libraries, path mappings,
  correction mode, waiting window, match check on/off.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Every wrong Plex match on a new arrival is listed in the Plex tab within 30 minutes of
  Plex picking up the files, for movies and series alike.
- **SC-002**: No item is ever reported as a wrong match when Plex and Radarr/Sonarr share an
  external identifier (zero false alarms on correctly matched items in a test library).
- **SC-003**: Fixing a listed wrong match takes the owner one tap from the Plex tab and under
  10 seconds from opening it, in "report and fix on click" mode.
- **SC-004**: 100 % of corrections made by Triage appear in the history and can be undone, and an
  undo restores the previous match in Plex.
- **SC-005**: In "report only" mode and during scans, zero changes are made in Plex without an
  explicit owner action.
- **SC-006**: A scan of a 1,000-item library completes in under 30 minutes without making Plex,
  Radarr or Sonarr unavailable.
- **SC-007**: Every new screen is complete and usable on a 360-pixel-wide phone screen and on a
  desktop, in both languages.

## Assumptions

- **Constitution dependency**: the current constitution (Principle I) only allows Triage to change
  a movie's root folder. Corrections in Plex (Stories 2 and 4) therefore require a constitution
  amendment before implementation, extending the allowed changes to an item's Plex match, under the
  same guarantees: traceable, reversible, never automatic without certainty, never on media files.
  Reporting (Stories 1, 3, 5, 6) does not need it.
- The media server is **Plex**; Jellyfin and Emby are out of scope for this feature. The series
  manager is **Sonarr**; the movie manager remains **Radarr**. The request portal remains
  Overseerr or Jellyseerr (optional for this feature).
- Plex attaches external identifiers (TMDB, IMDb, TVDB) to matched items, and its matching
  can be changed to a title identified by such an identifier; this will be confirmed during
  planning on a real server. If Plex cannot target an exact identifier, the fix action falls back to
  offering Plex's own candidates for the owner to choose, never an automatic correction.
- "Certain" means the Radarr/Sonarr item gives an external identifier and Plex finds the title
  carrying that same identifier; nothing else counts as certain.
- The default correction mode is "report and fix on click": useful from day one, with the owner in
  the loop, consistent with Triage's "safe by default" stance.
- The default waiting window is 2 hours after import; periodic re-checks of "not in Plex yet" items
  continue daily until they appear or are closed.
- The Plex tab is part of the same single-owner interface; household members never sign in.
- The existing movie sorting is unchanged; the match check is a separate, optional capability that
  reuses the same scans, history and notification conventions. Email notifications for Plex
  problems are not part of this feature (the dashboard count and the tab are enough to start).
- Match history is kept like the decision history (indefinitely, purgeable by date).
