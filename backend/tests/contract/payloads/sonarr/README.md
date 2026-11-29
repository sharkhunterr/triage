# Synthetic payloads — sonarr

These files are **synthetic**: no real server was recorded. They are modelled on the public API
shapes of Sonarr API v3 (`system/status`, `rootfolder`, `series`, `history/since` import events, `config/naming`), with made-up identifiers, titles and paths.

They feed the contract tests of feature 002 (Plex match check, GitLab #35). Replace them with real,
anonymised recordings during the quickstart validation (`specs/002-plex-match-check/quickstart.md`)
and keep the cases they cover.
