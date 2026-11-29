# Quickstart: validate the Plex match check end to end

Against a test Plex, Radarr and Sonarr (never the household's production libraries for the
correction steps).

1. **Connect** — Settings → Plex (URL, token) → Test: libraries listed; tick one movie and one TV
   library. Settings → Sonarr → Test: root folders listed. Status shows Plex and Sonarr healthy.
2. **Map paths** — if Plex sees `/data/movies` and Radarr `/movies`, add the mapping; the preview
   shows a Radarr folder, its Plex path, and "Plex item found".
3. **Enable** — Settings → Plex match check: on, mode "report and fix on click", window 120 min.
   Copy the Radarr and Sonarr webhook URLs into each app (Connect → Webhook → On Import/Upgrade)
   and press *Test* in Radarr/Sonarr: Triage logs the test event.
4. **Correct item** — import a movie Plex matches correctly: within the window the check is
   *correct*; nothing appears in the Plex tab; the dashboard count is unchanged.
5. **Wrong match** — in the test Plex, *Fix Match* a movie to another title (e.g. Dune 2021 → Dune
   1984), then *Re-check* it (or re-import): it appears in Matching › To settle as *wrong match* with expected/actual titles
   and an "Open in Plex" link.
6. **Fix and undo** — tap *Fix in Plex*: Plex shows the expected title; the item becomes *fixed*;
   Activity › History (filter *Matching*) shows before/after. Tap *Undo*: Plex shows the previous title again. (Validates R2 on
   this Plex version: id search, PUT match, post-check.)
7. **Series** — same as 5–6 with a show matched to another show (US/UK pair): one line per series.
8. **Automatic mode** — switch to "fix automatically", break a match again, re-check: corrected
   without action and recorded as automatic; undo it; re-check: stays listed, not re-corrected.
9. **Scan** — Matching › Check → Radarr root folder: progress, cancel works; results grouped by
   outcome; in every mode nothing changes in Plex until *Fix* or *Fix all certain*.
10. **Outage** — stop Plex: status shows it in error; a new import waits instead of reporting a
    problem; restart Plex: the check completes.
11. **Tip** — set Radarr's movie folder format without `{tmdb-…}`: Settings › Status and Matching ›
    Check show the tip; add it back: the tip disappears.
12. **Phone** — repeat 5–6 at 360 px width in French and English.
