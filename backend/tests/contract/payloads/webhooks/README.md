# Synthetic payloads — webhooks

These files are **synthetic**: no real server was recorded. They are modelled on the public API
shapes of Radarr and Sonarr *Connect → Webhook* bodies (`Download` as an import and as an upgrade, `Test`), with made-up identifiers, titles and paths.

They feed the contract tests of feature 002 (Plex match check, GitLab #35). Replace them with real,
anonymised recordings during the quickstart validation (`specs/002-plex-match-check/quickstart.md`)
and keep the cases they cover.
