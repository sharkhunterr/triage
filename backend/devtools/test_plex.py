"""Test Plex — a small stand-in for Plex Media Server, to try the Plex match check by hand.

Development tool only: never ship it, never expose it outside the LAN. It answers the subset of the
Plex HTTP API that Triage's Plex adapter uses (contracts/external-services.md) and builds its
libraries from the test Radarr and Sonarr, so every movie or series there has a Plex item whose
files live in the same folder, seen under another prefix (``/movies`` → ``/data/movies``,
``/tv`` → ``/data/tv``) to exercise the path mappings.

A few items start broken on purpose (wrong match, unmatched, not in Plex yet, merged, split, legacy
agent), and the control page (``/``, also served as ``/web/index.html`` so Triage's "Open in Plex"
links land on it) breaks or repairs any item, simulates outages and refused corrections, and sends
Radarr/Sonarr import webhooks to Triage. Every Plex API call is logged on the page, writes
highlighted, to see exactly what Triage did.

Run (from ``backend/``)::

    TEST_PLEX_TRIAGE_DB=../.dev-config/triage.db uv run python devtools/test_plex.py

Environment:
    TEST_PLEX_TRIAGE_DB   Triage's SQLite file: Radarr/Sonarr URLs and keys and the webhook secret
                          are read from Triage's own settings (never printed nor sent to the page)
    TEST_PLEX_TRIAGE_URL  where to send the simulated imports (default: Triage's base_url setting)
    TEST_PLEX_TOKEN       the token Triage must send (default ``triage-test-token``)
    TEST_PLEX_STATE       state file (default ``../.dev-config/test-plex.json``)
    TEST_PLEX_PORT        default 32400
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import posixpath
import secrets
import sqlite3
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

TOKEN = os.environ.get("TEST_PLEX_TOKEN", "triage-test-token")
STATE_FILE = Path(os.environ.get("TEST_PLEX_STATE", "../.dev-config/test-plex.json"))
TRIAGE_DB = os.environ.get("TEST_PLEX_TRIAGE_DB", "../.dev-config/triage.db")
MACHINE = "triage-test-plex"
VERSION = "1.41.3.9314-test"
LIBRARIES = {
    "1": {
        "title": "Films",
        "type": "movie",
        "agent": "tv.plex.agents.movie",
        "root": "/data/movies",
        "manager_root": "/movies",
        "app": "radarr",
    },
    "2": {
        "title": "Séries",
        "type": "show",
        "agent": "tv.plex.agents.series",
        "root": "/data/tv",
        "manager_root": "/tv",
        "app": "sonarr",
    },
}
# Look-alikes that are not in the test Radarr/Sonarr, fetched by id from their lookup APIs, so a
# wrong match can point to a real other title.
DECOY_MOVIES = (8587, 76600, 841, 438631)  # The Lion King 1994, Avatar 2022, Dune 1984, Dune 2021
DECOY_SHOWS = (76107, 79400)  # Doctor Who 1963, Shameless (UK)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if not _load():
        await rebuild()
    yield


app = FastAPI(title="Test Plex", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
lock = asyncio.Lock()
calls: deque[dict[str, Any]] = deque(maxlen=300)
state: dict[str, Any] = {}


# ---------------------------------------------------------------------------------------- state
def _triage_settings() -> dict[str, Any]:
    with sqlite3.connect(f"file:{TRIAGE_DB}?mode=ro", uri=True) as db:
        row = db.execute("select value from setting where key = 'app'").fetchone()
    return json.loads(row[0]) if row else {}


def _load() -> bool:
    if not STATE_FILE.exists():
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        return False
    state.update(json.loads(STATE_FILE.read_text()))
    return True


def _save() -> None:
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    tmp.replace(STATE_FILE)


def guid_for(kind: str, key: int) -> str:
    return f"plex://{kind}/" + hashlib.sha1(f"{kind}:{key}".encode()).hexdigest()[:24]  # noqa: S324


def _entry(kind: str, title: str, year: Any, imdb: Any, tmdb: Any, tvdb: Any, manager: Any) -> dict[str, Any]:
    return {
        "type": kind,
        "title": title,
        "year": year or None,
        "imdb": imdb or None,
        "tmdb": tmdb or None,
        "tvdb": tvdb or None,
        "manager_id": manager,
    }


async def _manager(client: httpx.AsyncClient, app_name: str, path: str, **params: Any) -> Any:
    section = _triage_settings().get(app_name) or {}
    if not section.get("url") or not section.get("api_key"):
        return None
    response = await client.get(
        f"{section['url'].rstrip('/')}/api/v3{path}", params=params, headers={"X-Api-Key": section["api_key"]}
    )
    response.raise_for_status()
    return response.json()


async def sync() -> dict[str, int]:
    """Add a Plex item for every Radarr movie / Sonarr series not yet known; keep the others."""
    catalog: dict[str, Any] = state.setdefault("catalog", {})
    items: dict[str, Any] = state.setdefault("items", {})
    known = {(i["app"], i["manager_id"]) for i in items.values() if i.get("manager_id")}
    added = {"movie": 0, "show": 0}
    async with httpx.AsyncClient(timeout=60) as client:
        for kind, app_name, library_id in (("movie", "radarr", "1"), ("show", "sonarr", "2")):
            rows = await _manager(client, app_name, "/movie" if kind == "movie" else "/series") or []
            for row in rows:
                ident = row["tmdbId"] if kind == "movie" else row["tvdbId"]
                guid = guid_for(kind, ident)
                catalog[guid] = _entry(
                    kind,
                    row["title"],
                    row.get("year"),
                    row.get("imdbId"),
                    row.get("tmdbId"),
                    row.get("tvdbId"),
                    row["id"],
                )
                if (app_name, row["id"]) in known:
                    continue
                root = LIBRARIES[library_id]
                folder = root["root"] + row["path"][len(root["manager_root"]) :]
                rating_key = str(state["next_key"])
                state["next_key"] += 1
                items[rating_key] = {
                    "library": library_id,
                    "type": kind,
                    "folders": [folder],
                    "guid": guid,
                    "expected": guid,
                    "app": app_name,
                    "manager_id": row["id"],
                    "hidden_until": 0,
                    "legacy": False,
                }
                added[kind] += 1
            for ident in DECOY_MOVIES if kind == "movie" else DECOY_SHOWS:
                if guid_for(kind, ident) in catalog:
                    continue
                if kind == "movie":
                    found = await _manager(client, app_name, "/movie/lookup/tmdb", tmdbId=ident)
                    found = [found] if isinstance(found, dict) else found
                else:
                    found = await _manager(client, app_name, "/series/lookup", term=f"tvdb:{ident}")
                for row in found or []:
                    catalog[guid_for(kind, ident)] = _entry(
                        kind,
                        row["title"],
                        row.get("year"),
                        row.get("imdbId"),
                        row.get("tmdbId"),
                        row.get("tvdbId"),
                        None,
                    )
                    break
    return added


def _by_ids(kind: str, **ids: Any) -> str | None:
    for guid, entry in state["catalog"].items():
        if entry["type"] == kind and all(entry.get(k) == v for k, v in ids.items()):
            return guid
    return None


def _item_of(kind: str, **ids: Any) -> str | None:
    guid = _by_ids(kind, **ids)
    return next((rk for rk, i in state["items"].items() if i["expected"] == guid), None)


def seed_scenarios() -> list[str]:
    """The broken cases the match check must catch, on titles of the test libraries."""
    done = []
    items = state["items"]

    def wrong(kind: str, own: dict[str, Any], other: dict[str, Any], label: str) -> None:
        rk, guid = _item_of(kind, **own), _by_ids(kind, **other)
        if rk and guid:
            items[rk]["guid"] = guid
            done.append(label)

    wrong("movie", {"tmdb": 420818}, {"tmdb": 8587}, "Le Roi Lion 2019 → associé à celui de 1994")
    wrong("movie", {"tmdb": 19995}, {"tmdb": 76600}, "Avatar 2009 → associé à La Voie de l'eau")
    wrong("show", {"tvdb": 73244}, {"tvdb": 78107}, "The Office (US) → associé à The Office (UK)")
    wrong("show", {"tvdb": 78804}, {"tvdb": 76107}, "Doctor Who 2005 → associé à celui de 1963")
    for kind, ids, label in (
        ("movie", {"tmdb": 10494}, "Perfect Blue → non associé"),
        ("show", {"tvdb": 334824}, "Dark → non associé"),
    ):
        if rk := _item_of(kind, **ids):
            items[rk]["guid"] = f"local://{rk}"
            done.append(label)
    if rk := _item_of("movie", tmdb=116149):
        items[rk]["hidden_until"] = -1
        done.append("Paddington → pas encore dans Plex")
    if (rk := _item_of("movie", tmdb=129)) and (other := _item_of("movie", tmdb=4935)):
        items[rk]["folders"] += items[other]["folders"]
        items[other]["hidden_until"] = -1
        done.append("Le Voyage de Chihiro + Le Château ambulant → fusionnés en un seul élément")
    if rk := _item_of("movie", tmdb=27205):
        twin = str(state["next_key"])
        state["next_key"] += 1
        items[twin] = {**items[rk], "folders": list(items[rk]["folders"]), "twin_of": rk}
        done.append("Inception → scindé en deux éléments Plex")
    if rk := _item_of("movie", tmdb=603):
        items[rk]["legacy"] = True
        done.append("Matrix → ancien agent IMDb (correct)")
    return done


async def rebuild() -> list[str]:
    state.clear()
    state.update(
        {
            "next_key": 1001,
            "catalog": {},
            "items": {},
            "down": False,
            "ignore_matches": False,
            "fail_matches": False,
        }
    )
    await sync()
    seeds = seed_scenarios()
    state["seeds"] = seeds
    _save()
    return seeds


# ------------------------------------------------------------------------------------ Plex view
def visible(item: dict[str, Any]) -> bool:
    until = item.get("hidden_until") or 0
    return until == 0 or (until > 0 and time.time() >= until)


def _basename(folder: str) -> str:
    return posixpath.basename(folder.rstrip("/"))


def render(rating_key: str, item: dict[str, Any]) -> dict[str, Any]:
    library = LIBRARIES[item["library"]]
    entry = state["catalog"].get(item["guid"])
    data: dict[str, Any] = {
        "ratingKey": rating_key,
        "key": f"/library/metadata/{rating_key}",
        "type": item["type"],
        "librarySectionID": int(item["library"]),
        "librarySectionTitle": library["title"],
        "librarySectionKey": f"/library/sections/{item['library']}",
        "addedAt": 1732000000,
    }
    if entry is None:  # unmatched: Plex shows the folder name and has no external id
        name = _basename(item["folders"][0])
        data.update(guid=f"local://{rating_key}", title=name.rsplit(" (", 1)[0], Guid=[])
    else:
        tags = [f"imdb://{entry['imdb']}"] if entry.get("imdb") else []
        tags += [f"tmdb://{entry['tmdb']}"] if entry.get("tmdb") else []
        tags += [f"tvdb://{entry['tvdb']}"] if entry.get("tvdb") else []
        data.update(
            guid=item["guid"], title=entry["title"], year=entry["year"], Guid=[{"id": t} for t in tags]
        )
        if item.get("legacy") and entry.get("imdb"):
            data.update(guid=f"com.plexapp.agents.imdb://{entry['imdb']}?lang=fr")
            data.pop("Guid")
    if item["type"] == "show":
        data["Location"] = [{"path": f} for f in item["folders"]]
        data["childCount"] = 1
    else:
        data["Media"] = [
            {
                "id": int(rating_key) * 10 + n,
                "container": "mkv",
                "videoResolution": "1080",
                "Part": [
                    {"id": int(rating_key) * 10 + n, "file": f"{f}/{_basename(f)}.mkv", "container": "mkv"}
                ],
            }
            for n, f in enumerate(item["folders"])
        ]
    return data


def container(**content: Any) -> dict[str, Any]:
    return {"MediaContainer": {"size": len(next(iter(content.values()), []) or []), **content}}


def authorised(request: Request) -> None:
    given = request.headers.get("X-Plex-Token") or request.query_params.get("X-Plex-Token") or ""
    if not secrets.compare_digest(given.encode(), TOKEN.encode()):
        raise HTTPException(401, "Unauthorized")
    if state.get("down"):
        raise HTTPException(503, "Plex is down (test switch)")


@app.middleware("http")
async def log_calls(request: Request, call_next: Any) -> Any:
    response = await call_next(request)
    path = request.url.path
    if not path.startswith(("/_test", "/web", "/favicon")) and path != "/":
        params = {k: v for k, v in request.query_params.items() if k.lower() != "x-plex-token"}
        calls.appendleft(
            {
                "at": time.strftime("%H:%M:%S"),
                "method": request.method,
                "path": path,
                "params": params,
                "status": response.status_code,
                "write": request.method != "GET",
            }
        )
    return response


@app.get("/identity")
async def identity() -> Any:
    # Real Plex answers /identity without a token.
    return {"MediaContainer": {"size": 0, "claimed": True, "machineIdentifier": MACHINE, "version": VERSION}}


@app.get("/library/sections")
async def sections(request: Request) -> Any:
    authorised(request)
    return container(
        Directory=[
            {
                "key": key,
                "type": lib["type"],
                "title": lib["title"],
                "agent": lib["agent"],
                "scanner": "Plex Movie" if lib["type"] == "movie" else "Plex TV Series",
                "language": "fr-FR",
                "Location": [{"id": int(key), "path": lib["root"]}],
            }
            for key, lib in LIBRARIES.items()
        ]
    )


@app.get("/library/sections/{section}/all")
async def section_all(section: str, request: Request) -> Any:
    authorised(request)
    if section not in LIBRARIES:
        raise HTTPException(404, "Not Found")
    rows = [render(rk, i) for rk, i in state["items"].items() if i["library"] == section and visible(i)]

    def number(name: str, default: int) -> int:
        raw = request.query_params.get(name) or request.headers.get(name) or ""
        return int(raw) if raw.isdigit() else default

    start, size = number("X-Plex-Container-Start", 0), number("X-Plex-Container-Size", 10_000)
    page = rows[start : start + size]
    return {
        "MediaContainer": {
            "size": len(page),
            "totalSize": len(rows),
            "offset": start,
            "librarySectionID": int(section),
            "Metadata": page,
        }
    }


def _visible_item(rating_key: str) -> dict[str, Any]:
    item = state["items"].get(rating_key)
    if item is None or not visible(item):
        raise HTTPException(404, "Not Found")
    return item


@app.get("/library/metadata/{rating_key}")
async def metadata(rating_key: str, request: Request) -> Any:
    authorised(request)
    return container(Metadata=[render(rating_key, _visible_item(rating_key))])


@app.get("/library/metadata/{rating_key}/matches")
async def matches(rating_key: str, request: Request) -> Any:
    authorised(request)
    item = _visible_item(rating_key)
    title = (request.query_params.get("title") or "").strip()
    kind = item["type"]
    found: list[str] = []
    prefix, _, value = title.partition("-")
    if prefix == "imdb" and kind == "movie":  # Plex's series agent has no IMDb search
        found = [g for g, e in state["catalog"].items() if e["type"] == kind and e.get("imdb") == value]
    elif prefix in ("tmdb", "tvdb") and value.isdigit():
        found = [g for g, e in state["catalog"].items() if e["type"] == kind and e.get(prefix) == int(value)]
    elif title:
        found = [
            g
            for g, e in state["catalog"].items()
            if e["type"] == kind and title.lower() in e["title"].lower()
        ][:10]
    results = [
        {
            "type": kind,
            "guid": g,
            "name": state["catalog"][g]["title"],
            "year": state["catalog"][g]["year"],
            "score": 100 if prefix in ("imdb", "tmdb", "tvdb") else 80,
            "thumb": "",
        }
        for g in found
    ]
    return container(SearchResult=results)


@app.put("/library/metadata/{rating_key}/match")
async def match(rating_key: str, request: Request) -> Any:
    authorised(request)
    async with lock:
        item = _visible_item(rating_key)
        if state.get("fail_matches"):
            raise HTTPException(500, "Internal Server Error (test switch)")
        guid = request.query_params.get("guid") or ""
        if guid not in state["catalog"]:
            raise HTTPException(400, "Bad Request")
        if not state.get("ignore_matches"):
            item.update(guid=guid, legacy=False)
            _save()
    return JSONResponse(None, status_code=200)


@app.put("/library/metadata/{rating_key}/unmatch")
async def unmatch(rating_key: str, request: Request) -> Any:
    authorised(request)
    async with lock:
        item = _visible_item(rating_key)
        item.update(guid=f"local://{rating_key}", legacy=False)
        _save()
    return JSONResponse(None, status_code=200)


# ------------------------------------------------------------------------------- control page
def outcome(rating_key: str, item: dict[str, Any]) -> str:
    if not visible(item):
        return "absent"
    if item["guid"].startswith("local://"):
        return "unmatched"
    sharing = [i for i in state["items"].values() if visible(i) and set(i["folders"]) & set(item["folders"])]
    if len(item["folders"]) > 1:
        return "merged"
    if len(sharing) > 1:
        return "split"
    return "correct" if item["guid"] == item["expected"] else "wrong"


@app.get("/_test/state")
async def test_state() -> Any:
    rows = []
    for rk, item in state["items"].items():
        expected = state["catalog"].get(item["expected"], {})
        current = state["catalog"].get(item["guid"])
        rows.append(
            {
                "rating_key": rk,
                "type": item["type"],
                "app": item["app"],
                "manager_id": item["manager_id"],
                "expected": f"{expected.get('title')} ({expected.get('year')})",
                "plex": f"{current['title']} ({current['year']})" if current else "— non associé —",
                "folders": item["folders"],
                "outcome": outcome(rk, item),
                "legacy": item.get("legacy", False),
                "hidden_until": item.get("hidden_until", 0),
                "twin": bool(item.get("twin_of")),
            }
        )
    catalog = sorted(
        (
            {"guid": g, "type": e["type"], "label": f"{e['title']} ({e['year']})"}
            for g, e in state["catalog"].items()
        ),
        key=lambda e: e["label"],
    )
    return {
        "items": rows,
        "catalog": catalog,
        "calls": list(calls),
        "seeds": state.get("seeds", []),
        "switches": {k: state.get(k, False) for k in ("down", "ignore_matches", "fail_matches")},
        "token": TOKEN,
        "now": time.time(),
    }


async def _send_import(item: dict[str, Any]) -> str:
    settings = _triage_settings()
    secret = (settings.get("match_check") or {}).get("webhook_secret") or ""
    base = os.environ.get("TEST_PLEX_TRIAGE_URL") or settings.get("base_url") or "http://localhost:9393"
    if not secret:
        return "Triage n'a pas encore de secret de webhook (Réglages → Vérification Plex)"
    key = "movie" if item["app"] == "radarr" else "series"
    entry = state["catalog"].get(item["expected"], {})
    payload = {
        "eventType": "Download",
        "isUpgrade": False,
        key: {"id": item["manager_id"], "title": entry.get("title"), "year": entry.get("year")},
    }
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.post(
            f"{base.rstrip('/')}/api/v1/webhooks/{item['app']}", params={"secret": secret}, json=payload
        )
    try:
        answer = response.json().get("result", response.text)
    except ValueError:
        answer = response.text
    return f"Triage a répondu {response.status_code} : {answer}"


@app.post("/_test/items/{rating_key}/{action}")
async def item_action(rating_key: str, action: str, request: Request) -> Any:
    body = (
        await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    )
    async with lock:
        item = state["items"].get(rating_key)
        if item is None:
            raise HTTPException(404, "unknown item")
        message = "ok"
        if action == "match":
            if body.get("guid") not in state["catalog"]:
                raise HTTPException(400, "unknown title")
            item.update(guid=body["guid"], legacy=False)
        elif action == "unmatch":
            item["guid"] = f"local://{rating_key}"
        elif action == "reset":
            item.update(guid=item["expected"], legacy=False, hidden_until=0)
        elif action == "hide":
            item["hidden_until"] = -1
        elif action == "show":
            item["hidden_until"] = 0
        elif action == "import_later":  # Plex "sees" the files 3 minutes after the import
            item["hidden_until"] = time.time() + 180
        elif action == "import":
            pass
        else:
            raise HTTPException(404, "unknown action")
        _save()
    if action in ("import", "import_later"):
        message = await _send_import(item)
    return {"message": message}


@app.post("/_test/switches")
async def switches(request: Request) -> Any:
    body = await request.json()
    async with lock:
        for key in ("down", "ignore_matches", "fail_matches"):
            if key in body:
                state[key] = bool(body[key])
        _save()
    return {"message": "ok"}


@app.post("/_test/resync")
async def resync() -> Any:
    async with lock:
        added = await sync()
        _save()
    return {"message": f"{added['movie']} film(s) et {added['show']} série(s) ajoutés"}


@app.post("/_test/rebuild")
async def rebuild_all() -> Any:
    async with lock:
        seeds = await rebuild()
    return {"message": f"Bibliothèques reconstruites, {len(seeds)} cas cassés remis"}


@app.get("/", response_class=HTMLResponse)
@app.get("/web/index.html", response_class=HTMLResponse)
async def page() -> Any:
    return HTMLResponse(PAGE)


PAGE = (Path(__file__).parent / "test_plex.html").read_text()


if __name__ == "__main__":
    uvicorn.run(
        app,
        host=os.environ.get("TEST_PLEX_HOST", "0.0.0.0"),  # noqa: S104 - LAN dev tool
        port=int(os.environ.get("TEST_PLEX_PORT", "32400")),
        log_level="warning",
    )
