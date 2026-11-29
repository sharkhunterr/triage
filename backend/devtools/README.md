# Development tools

Not part of the shipped image.

## Test Plex (`test_plex.py`)

A small stand-in for Plex Media Server, used to run the Plex match check by hand without a real
Plex. It answers the Plex calls that Triage makes (see
`specs/002-plex-match-check/contracts/external-services.md`). Its libraries are built from the test
Radarr and Sonarr. Plex sees the folders under `/data/movies` and `/data/tv`, while Radarr and Sonarr
see them under `/movies` and `/tv`, so the path mappings are exercised too.

```sh
cd backend
TEST_PLEX_TRIAGE_DB=../.dev-config/triage.db uv run python devtools/test_plex.py   # :32400
```

The control page is at `http://<host>:32400/`. The same page is served at `/web/index.html`, so
"Open in Plex" links from Triage land on it. From the page you can:

- **Associate an item with another title** (a wrong match), remove the association (unmatched),
  take the item out of Plex (not in Plex yet) or put it back to the right title.
- **Simulate an import**: send Triage the Radarr/Sonarr `Download` webhook, using the secret stored
  in Triage's settings. *Import + late Plex* hides the item for 3 minutes, which exercises the
  waiting loop.
- **Use the switches**: Plex down (503), Fix Match accepted without effect, Fix Match refused (500).
- **Read the call log**: every Plex call Triage made, with writes in red.

A few cases start broken on purpose:

| Case | Items |
|---|---|
| Wrong match | The Lion King 2019 → 1994, Avatar → The Way of Water, The Office (US) → (UK), Doctor Who 2005 → 1963 |
| Unmatched | Perfect Blue, Dark |
| Not in Plex | Paddington |
| Merged | Spirited Away and Howl's Moving Castle in one item |
| Split | Inception in two items |
| Legacy agent | The Matrix (`com.plexapp.agents.imdb://`), correct |

The state is kept in `.dev-config/test-plex.json`; *Rebuild everything* starts over.

In Triage, set Plex to `http://<host>:32400` with the token `triage-test-token` (overridden by
`TEST_PLEX_TOKEN`). Add two path mappings: `/data/movies` → `/movies` and `/data/tv` → `/tv`.
