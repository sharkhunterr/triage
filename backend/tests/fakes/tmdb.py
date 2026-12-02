from triage.adapters.types import ServiceCheck, ServiceError, TmdbDetails, TmdbHit


class FakeTmdb:
    def __init__(self) -> None:
        self.details_by_id: dict[int, TmdbDetails] = {}
        self.calls: list[int] = []
        self.down = False
        self.gone: set[int] = set()  # ids TMDB no longer knows (HTTP 404)
        self.hits: dict[str, list[TmdbHit]] = {}  # what a search finds, by its lower-cased query
        self.searches: list[tuple[str, int | None]] = []
        self.images: dict[str, bytes] = {}  # url -> the image TMDB serves

    def set(self, tmdb_id: int, **fields: object) -> None:
        self.details_by_id[tmdb_id] = TmdbDetails(
            **{k: tuple(v) if isinstance(v, list) else v for k, v in fields.items()}  # type: ignore[arg-type]
        )

    async def check(self) -> ServiceCheck:
        return ServiceCheck(not self.down, "TMDB reachable" if not self.down else "timed out")

    async def search(self, query: str, year: int | None = None) -> list[TmdbHit]:
        self.searches.append((query, year))
        if self.down:
            raise ServiceError("TMDB", "timed out")
        return list(self.hits.get(query.casefold(), []))

    async def image(self, url: str) -> bytes | None:
        return self.images.get(url)

    async def details(self, tmdb_id: int) -> TmdbDetails:
        self.calls.append(tmdb_id)
        if self.down:
            raise ServiceError("TMDB", "timed out")
        if tmdb_id in self.gone:
            raise ServiceError("TMDB", "not found", retryable=False, missing=True)
        return self.details_by_id.get(tmdb_id, TmdbDetails())
