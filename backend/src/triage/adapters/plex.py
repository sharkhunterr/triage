"""Plex Media Server HTTP API (research R1, R2). Only the calls of
contracts/external-services.md: reads of the libraries and items, the Fix Match search, and the two
writes ``match`` / ``unmatch``. Never a delete, a library scan or refresh, nor a metadata edit."""

import posixpath
from typing import Any
from urllib.parse import quote

import httpx

from triage.adapters.http import request_json, timed_check
from triage.adapters.types import (
    ExternalIds,
    PlexCandidate,
    PlexItem,
    PlexLibrary,
    ServiceCheck,
    ServiceError,
)
from triage.domain.paths import normalize

SERVICE = "Plex"
PAGE = 200  # items per page of a library listing (research R8)
MAX_PAGES = 500
WATCHABLE = ("movie", "show")

# Legacy agents carry the id in the guid: com.plexapp.agents.imdb://tt0111161?lang=en
_LEGACY = {
    "com.plexapp.agents.imdb": "imdb",
    "com.plexapp.agents.themoviedb": "tmdb",
    "com.plexapp.agents.thetvdb": "tvdb",
}


def _int(value: str) -> int | None:
    return int(value) if value.isdigit() and int(value) > 0 else None


def _imdb(value: str) -> str | None:
    return value if value.startswith("tt") and value[2:].isdigit() else None


def parse_ids(guid: str, tags: list[str]) -> ExternalIds:
    """The external ids of an item: its ``Guid`` tags (``imdb://tt…``, ``tmdb://…``, ``tvdb://…``),
    else the id a legacy agent put in the guid itself."""
    found: dict[str, Any] = {}
    for tag in tags:
        scheme, _, value = tag.partition("://")
        if scheme == "imdb" and (imdb := _imdb(value)):
            found.setdefault("imdb", imdb)
        elif scheme in ("tmdb", "tvdb") and (number := _int(value)):
            found.setdefault(scheme, number)
    if not tags:
        agent, _, rest = guid.partition("://")
        kind = _LEGACY.get(agent)
        value = rest.split("?", 1)[0].split("/", 1)[0]
        if kind == "imdb" and (imdb := _imdb(value)):
            found["imdb"] = imdb
        elif kind in ("tmdb", "tvdb") and (number := _int(value)):
            found[kind] = number
    return ExternalIds(**found)


def _positive(value: Any) -> int | None:
    return value if isinstance(value, int) and value > 0 else None


def _folders(data: dict[str, Any]) -> tuple[str, ...]:
    """Movies: the folder of each file; shows: the series folder(s). In Plex's order, once each."""
    if data.get("type") == "show":
        paths = [normalize(str(loc["path"])) for loc in data.get("Location") or [] if loc.get("path")]
    else:
        paths = [
            posixpath.dirname(normalize(str(part["file"])))
            for media in data.get("Media") or []
            for part in media.get("Part") or []
            if part.get("file")
        ]
    return tuple(dict.fromkeys(p for p in paths if p))


def parse_item(data: dict[str, Any], library_id: str | None = None) -> PlexItem:
    guid = str(data.get("guid") or "")
    tags = [str(g["id"]) for g in data.get("Guid") or [] if g.get("id")]
    year = data.get("year")
    return PlexItem(
        rating_key=str(data["ratingKey"]),
        library_id=str(data.get("librarySectionID") or library_id or ""),
        type=str(data.get("type") or ""),
        title=str(data.get("title") or "?"),
        year=int(year) if isinstance(year, int) and year > 0 else None,
        guid=guid,
        ids=parse_ids(guid, tags),
        folders=_folders(data),
        duration_ms=_positive(data.get("duration")),
        files=tuple(
            dict.fromkeys(
                posixpath.basename(normalize(str(part["file"])))
                for media in data.get("Media") or []
                for part in media.get("Part") or []
                if part.get("file")
            )
        ),
        thumb=str(data["thumb"]) if data.get("thumb") else None,
        summary=str(data["summary"]) if data.get("summary") else None,
    )


def _container(body: Any) -> dict[str, Any]:
    container = (body or {}).get("MediaContainer") if isinstance(body, dict) else None
    return container if isinstance(container, dict) else {}


class PlexClient:
    def __init__(self, url: str, token: str, client: httpx.AsyncClient | None = None) -> None:
        self._client = client or httpx.AsyncClient(timeout=30)
        self._base = url.rstrip("/")
        # the token travels in a header, never in a URL that could end up in a log
        self._headers = {"X-Plex-Token": token, "Accept": "application/json"}

    async def _call(self, method: str, path: str, params: dict[str, Any] | None = None) -> Any:
        return await request_json(
            self._client, SERVICE, method, f"{self._base}{path}", headers=self._headers, params=params
        )

    async def check(self) -> ServiceCheck:
        async def call() -> str:
            identity = _container(await self._call("GET", "/identity"))
            return f"Plex {identity.get('version', '?')}"

        return await timed_check(SERVICE, call)

    async def server_id(self) -> str:
        identity = _container(await self._call("GET", "/identity"))
        machine = identity.get("machineIdentifier")
        if not machine:
            raise ServiceError(SERVICE, "did not say which server it is")
        return str(machine)

    async def libraries(self) -> list[PlexLibrary]:
        sections = _container(await self._call("GET", "/library/sections")).get("Directory") or []
        return [
            PlexLibrary(
                id=str(s["key"]),
                title=str(s.get("title") or s["key"]),
                type=str(s["type"]),
                agent=str(s.get("agent") or ""),
                locations=tuple(
                    normalize(str(loc["path"])) for loc in s.get("Location") or [] if loc.get("path")
                ),
            )
            for s in sections
            if s.get("type") in WATCHABLE and s.get("key") is not None
        ]

    async def library_items(self, library_id: str) -> list[PlexItem]:
        """Every item of one library with its ids and folders, a page at a time."""
        items: list[PlexItem] = []
        for page in range(MAX_PAGES):
            container = _container(
                await self._call(
                    "GET",
                    f"/library/sections/{quote(library_id, safe='')}/all",
                    {"includeGuids": 1, "X-Plex-Container-Start": page * PAGE, "X-Plex-Container-Size": PAGE},
                )
            )
            batch = container.get("Metadata") or []
            items.extend(parse_item(m, library_id) for m in batch if m.get("ratingKey") is not None)
            total = container.get("totalSize")
            if len(batch) < PAGE or (isinstance(total, int) and len(items) >= total):
                break
        return items

    async def item(self, rating_key: str) -> PlexItem | None:
        try:
            body = await self._call(
                "GET", f"/library/metadata/{quote(rating_key, safe='')}", {"includeGuids": 1}
            )
        except ServiceError as exc:
            if exc.message == "not found":
                return None
            raise
        metadata = _container(body).get("Metadata") or []
        return parse_item(metadata[0]) if metadata else None

    async def matches(self, rating_key: str, title: str, agent: str) -> list[PlexCandidate]:
        """Plex's Fix Match search, by an id prefix (``imdb-tt…``, ``tmdb-…``, ``tvdb-…``)."""
        body = await self._call(
            "GET",
            f"/library/metadata/{quote(rating_key, safe='')}/matches",
            {"manual": 1, "title": title, "agent": agent},
        )
        results = _container(body).get("SearchResult") or []
        return [
            PlexCandidate(
                guid=str(r["guid"]),
                title=str(r.get("name") or "?"),
                year=r.get("year") if isinstance(r.get("year"), int) else None,
                score=r.get("score") if isinstance(r.get("score"), int) else None,
            )
            for r in results
            if r.get("guid")
        ]

    async def match(self, rating_key: str, guid: str, name: str, year: int | None) -> None:
        """Write: match the item to ``guid`` — the call of Plex's own Fix Match."""
        params: dict[str, Any] = {"guid": guid, "name": name}
        if year:
            params["year"] = year
        await self._call("PUT", f"/library/metadata/{quote(rating_key, safe='')}/match", params)

    async def poster(self, rating_key: str) -> tuple[bytes, str] | None:
        """The item's poster, resized by Plex; read through Triage so the token stays server side."""
        item = await self.item(rating_key)
        if item is None or not item.thumb:
            return None
        try:
            response = await self._client.get(
                f"{self._base}/photo/:/transcode",
                params={"width": 342, "height": 513, "minSize": 1, "upscale": 1, "url": item.thumb},
                headers={"X-Plex-Token": self._headers["X-Plex-Token"]},
            )
        except httpx.HTTPError as exc:
            raise ServiceError(SERVICE, "did not answer") from exc
        if response.status_code != 200:
            return None
        kind = response.headers.get("content-type", "image/jpeg").split(";")[0]
        return (response.content, kind) if kind.startswith("image/") else None

    async def unmatch(self, rating_key: str) -> None:
        """Write: put an item back to unmatched (undo of a correction of an unmatched item)."""
        await self._call("PUT", f"/library/metadata/{quote(rating_key, safe='')}/unmatch")

    async def split(self, rating_key: str) -> None:
        """Write: split an item that merged several titles' files — Plex's own "Split" (#43)."""
        await self._call("PUT", f"/library/metadata/{quote(rating_key, safe='')}/split")

    async def merge(self, rating_key: str, others: list[str]) -> None:
        """Write: merge items back into one (the undo of a split) — Plex's own "Merge"."""
        ids = ",".join(quote(k, safe="") for k in others)
        await self._call("PUT", f"/library/metadata/{quote(rating_key, safe='')}/merge", {"ids": ids})

    def web_url(self, rating_key: str, server_id: str) -> str:
        key = quote(f"/library/metadata/{rating_key}", safe="")
        return f"{self._base}/web/index.html#!/server/{quote(server_id, safe='')}/details?key={key}"
