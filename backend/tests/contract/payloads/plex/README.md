# Synthetic payloads — plex

These files are **synthetic**: no real server was recorded. They are modelled on the public API
shapes of Plex Media Server (`/identity`, `/library/sections`, a movie and a show section read with `includeGuids=1`, one item read by `ratingKey`, `/matches?manual=1` with one and with several candidates), with made-up identifiers, titles and paths.

They feed the contract tests of feature 002 (Plex match check, GitLab #35). Replace them with real,
anonymised recordings during the quickstart validation (`specs/002-plex-match-check/quickstart.md`)
and keep the cases they cover.
