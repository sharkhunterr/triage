"""TMDB API v3: one call per movie for genres, keywords, companies, certifications, images.

The movie is read in English, the language rules are written in (genres, keywords). The configured
language only picks the synopsis translation and the country whose age ratings are kept."""

import asyncio
import time
from typing import Any

import httpx

from triage.adapters.http import request_json, timed_check
from triage.adapters.types import CastMember, ServiceCheck, ServiceError, TmdbDetails, TmdbHit

SERVICE = "TMDB"
BASE = "https://api.themoviedb.org/3"


def _certifications(data: dict[str, Any], country: str) -> list[str]:
    return sorted(
        {
            rd["certification"]
            for entry in (data.get("release_dates") or {}).get("results") or []
            if entry.get("iso_3166_1") == country
            for rd in entry.get("release_dates") or []
            if rd.get("certification")
        }
    )


def _translated(data: dict[str, Any], language: str, country: str, key: str) -> str | None:
    """A translated field (overview, title): the country's own translation when there is one, even
    with that field empty (TMDB leaves the title empty when it equals the original: "Toy Story" in
    France must not become Quebec's "Histoire de jouets"); otherwise any of the language."""
    translations = [
        t
        for t in (data.get("translations") or {}).get("translations") or []
        if t.get("iso_639_1") == language
    ]
    own = next((t for t in translations if t.get("iso_3166_1") == country), None)
    if own is not None:
        value = (own.get("data") or {}).get(key)
        return str(value) if value else None
    other = next((t for t in translations if (t.get("data") or {}).get(key)), None)
    return str(other["data"][key]) if other else None


IMAGES = 8
CAST = 12


def _cast(data: dict[str, Any]) -> tuple[CastMember, ...]:
    """The first-billed actors, with their photo when TMDB has one."""
    people = sorted(
        (c for c in (data.get("credits") or {}).get("cast") or [] if c.get("name")),
        key=lambda c: c.get("order") if isinstance(c.get("order"), int) else 999,
    )
    return tuple(
        CastMember(
            name=str(c["name"]),
            character=str(c["character"]) if c.get("character") else None,
            photo=str(c["profile_path"]) if c.get("profile_path") else None,
        )
        for c in people[:CAST]
    )


def _images(data: dict[str, Any]) -> tuple[str, ...]:
    """Backdrops to recognise the movie by: stills without text first, the best voted first."""
    backdrops = (data.get("images") or {}).get("backdrops") or []
    ranked = sorted(backdrops, key=lambda b: (b.get("iso_639_1") is not None, -(b.get("vote_average") or 0)))
    return tuple(b["file_path"] for b in ranked if b.get("file_path"))[:IMAGES]


POSTER_BASE = "https://image.tmdb.org/t/p/w342"


def parse_details(data: dict[str, Any], language: str = "en-US") -> TmdbDetails:
    lang, _, country = language.partition("-")
    # the country's ratings, else the US ones (TMDB's most complete)
    certifications = _certifications(data, country) or _certifications(data, "US")
    return TmdbDetails(
        genres=tuple(g["name"] for g in data.get("genres") or [] if g.get("name")),
        keywords=tuple(
            k["name"] for k in (data.get("keywords") or {}).get("keywords") or [] if k.get("name")
        ),
        companies=tuple(c["name"] for c in data.get("production_companies") or [] if c.get("name")),
        certifications=tuple(certifications),
        original_language=data.get("original_language") or None,
        overview=_translated(data, lang, country, "overview") or data.get("overview") or None,
        title=_translated(data, lang, country, "title"),
        images=_images(data),
        wikidata_id=(data.get("external_ids") or {}).get("wikidata_id") or None,
        runtime=data["runtime"] if isinstance(data.get("runtime"), int) and data["runtime"] > 0 else None,
        poster_url=f"{POSTER_BASE}{data['poster_path']}" if data.get("poster_path") else None,
        year=_year(data.get("release_date")),
        cast=_cast(data),
        imdb_id=(data.get("external_ids") or {}).get("imdb_id") or data.get("imdb_id") or None,
    )


SEARCH_HITS = 12


def parse_hits(data: dict[str, Any]) -> list[TmdbHit]:
    return [
        TmdbHit(
            tmdb_id=int(r["id"]),
            title=str(r.get("title") or r.get("original_title") or "?"),
            year=_year(r.get("release_date")),
            poster_url=f"{POSTER_BASE}{r['poster_path']}" if r.get("poster_path") else None,
            overview=str(r["overview"]) if r.get("overview") else None,
        )
        for r in (data.get("results") or [])[:SEARCH_HITS]
        if isinstance(r.get("id"), int)
    ]


def _year(date: Any) -> int | None:
    """The year of TMDB's ``release_date`` (``"2016-12-14"``), when it has one."""
    head = date[:4] if isinstance(date, str) else ""
    return int(head) if head.isdigit() else None


class RateLimiter:
    """At most ``rate`` calls per second (TMDB asks for moderation; research R3)."""

    def __init__(self, rate: float) -> None:
        self._interval = 1.0 / rate
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            delay = self._next - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            self._next = max(time.monotonic(), self._next) + self._interval


# Shared by every client instance: adapters are rebuilt for each job, the rate limit is global.
SHARED_LIMITER = RateLimiter(4.0)


class TmdbClient:
    def __init__(
        self,
        api_key: str,
        client: httpx.AsyncClient | None = None,
        limiter: RateLimiter | None = None,
        language: str = "en-US",
    ) -> None:
        self._language = language
        self._client = client or httpx.AsyncClient(timeout=20)
        # A v4 read access token (long JWT) goes in the header; a v3 key in the query string.
        if api_key.count(".") == 2:
            self._auth: dict[str, Any] = {"headers": {"Authorization": f"Bearer {api_key}"}}
        else:
            self._auth = {"params": {"api_key": api_key}}
        self._limiter = limiter or SHARED_LIMITER

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        await self._limiter.wait()
        kwargs: dict[str, Any] = {k: dict(v) for k, v in self._auth.items()}
        kwargs.setdefault("params", {}).update(params or {})
        return await request_json(self._client, SERVICE, "GET", f"{BASE}{path}", **kwargs)

    async def check(self) -> ServiceCheck:
        async def call() -> str:
            await self._get("/configuration")
            return "TMDB reachable"

        return await timed_check(SERVICE, call)

    async def details(self, tmdb_id: int) -> TmdbDetails:
        lang = self._language.split("-")[0]
        data = await self._get(
            f"/movie/{tmdb_id}",
            {
                "append_to_response": "keywords,release_dates,translations,images,external_ids,credits",
                # images of the language, else English ones, and those without text ("null")
                "include_image_language": ",".join(dict.fromkeys([lang, "en", "null"])),
            },
        )
        return parse_details(data, self._language)

    async def image(self, url: str) -> bytes | None:
        """A TMDB image (a poster, to compare with Plex's, #48): only from TMDB's image host."""
        if not url.startswith("https://image.tmdb.org/t/p/"):
            return None
        try:
            response = await self._client.get(url)
        except httpx.HTTPError as exc:
            raise ServiceError(SERVICE, "did not answer") from exc
        kind = response.headers.get("content-type", "")
        if response.status_code != 200 or not kind.startswith("image/") or len(response.content) > 5_000_000:
            return None
        return response.content

    async def search(self, query: str, year: int | None = None) -> list[TmdbHit]:
        """Movies by title, in the configured language (#46)."""
        params = {"query": query[:200], "language": self._language, "include_adult": "false"}
        if year:
            params["year"] = str(year)
        return parse_hits(await self._get("/search/movie", params))
