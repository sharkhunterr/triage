"""The Plex match check, as pure functions (research R3, R4).

The chain: the request (when the portal has one), the Radarr movie or Sonarr series, and every
Plex item whose files lie in its folder (after path mapping). The outcome is decided by external
ids only — titles and years are kept as facts for the owner, never used to declare a match
correct (FR-007).
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from triage.adapters.types import ExternalIds, PlexItem, PlexLibrary, SeerrMedia
from triage.domain.match_judge import MANAGER_WRONG, Judgement, judge, normalize_title, stored_verdict
from triage.domain.paths import Mapping, is_under, normalize, translate

MOVIE, SERIES = "movie", "series"
PLEX_TYPE = {MOVIE: "movie", SERIES: "show"}

CORRECT = "correct"
WRONG_MATCH = "wrong_match"
UNMATCHED = "unmatched"
NOT_IN_PLEX = "not_in_plex"
FOLDER_NOT_FOUND = "folder_not_found"
MERGED = "merged"
SPLIT = "split"
CANNOT_VERIFY = "cannot_verify"
WAITING = "waiting"  # not an outcome of ``compare``: the job's state while Plex catches up

OUTCOMES = (
    CORRECT,
    WRONG_MATCH,
    UNMATCHED,
    NOT_IN_PLEX,
    FOLDER_NOT_FOUND,
    MERGED,
    SPLIT,
    CANNOT_VERIFY,
    WAITING,
)
PROBLEMS = (WRONG_MATCH, UNMATCHED, MERGED, SPLIT)  # what the owner has to settle
PENDING = (WAITING, NOT_IN_PLEX)  # what Plex has not picked up yet
JUDGED = (WRONG_MATCH, MERGED)  # where one side may hold the wrong title (match_judge)

# The ids compared, in the order they are shown: IMDb is not a show id for Plex's agents, but a
# Sonarr series may carry it, so it still counts when both sides have it.
ID_KINDS: dict[str, tuple[str, ...]] = {MOVIE: ("tmdb", "imdb"), SERIES: ("tvdb", "tmdb", "imdb")}


@dataclass(frozen=True)
class ManagerItem:
    """The Radarr movie or Sonarr series being checked."""

    kind: str  # movie | series
    id: int
    title: str
    year: int | None
    ids: ExternalIds
    folder: str
    runtime: int | None = None  # minutes, the official runtime of the title it holds
    file_s: int | None = None  # movie: the real length of its file, when Radarr knows it
    poster_url: str | None = None  # what the owner recognises it by, in the lists
    file_name: str | None = None  # movie: its file, as Radarr names it
    other_titles: tuple[str, ...] = ()  # movie: its original and alternative titles
    web_slug: str | None = None  # its address in Radarr's or Sonarr's web interface
    overview: str | None = None  # what the AI reads of its title (#43)

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "id": self.id,
            "title": self.title,
            "year": self.year,
            "ids": self.ids.as_dict(),
            "folder": self.folder,
            "runtime": self.runtime,
            "file_s": self.file_s,
            "poster_url": self.poster_url,
            "file_name": self.file_name,
            "web_slug": self.web_slug,
        }


@dataclass(frozen=True)
class RequestRef:
    """What the request portal says was asked for."""

    tmdb_id: int
    requested_by: str | None = None
    title: str | None = None  # the requested title, when TMDB tells it (shown on a mismatch)
    requested_at: datetime | None = None

    def as_dict(self) -> dict[str, Any]:
        found: dict[str, Any] = {
            "tmdb_id": self.tmdb_id,
            "title": self.title,
            "requested_by": self.requested_by,
        }
        if self.requested_at is not None:
            found["requested_at"] = self.requested_at.isoformat()
        return found


def item_dict(item: PlexItem) -> dict[str, Any]:
    return {
        "rating_key": item.rating_key,
        "library_id": item.library_id,
        "title": item.title,
        "year": item.year,
        "guid": item.guid,
        "ids": item.ids.as_dict(),
        "folders": list(item.folders),
        "duration_ms": item.duration_ms,
        "files": list(item.files),
    }


class LibraryIndex:
    """The watched Plex libraries, indexed by folder: each item is found from its own folder and
    from every folder above it, so one lookup answers "which items lie in this folder"."""

    def __init__(
        self, libraries: Sequence[PlexLibrary], by_folder: dict[tuple[str, str], list[PlexItem]]
    ) -> None:
        self.libraries = tuple(libraries)
        self._by_folder = by_folder

    @classmethod
    def build(cls, libraries: Iterable[PlexLibrary], items: Iterable[PlexItem]) -> "LibraryIndex":
        by_folder: dict[tuple[str, str], list[PlexItem]] = {}
        for item in items:
            seen: set[str] = set()
            for folder in item.folders:
                path = normalize(folder)
                while path and path not in seen:
                    seen.add(path)
                    by_folder.setdefault((item.type, path), []).append(item)
                    parent = path.rsplit("/", 1)[0] or ("/" if path != "/" else "")
                    path = parent if parent != path else ""
        return cls(list(libraries), by_folder)

    def items_in(self, folder: str, plex_type: str) -> tuple[PlexItem, ...]:
        """The items of this type whose files lie in ``folder`` or below it, once each."""
        found = self._by_folder.get((plex_type, normalize(folder)), [])
        return tuple({i.rating_key: i for i in found}.values())

    def covers(self, folder: str, plex_type: str) -> bool:
        """``folder`` lies inside a watched library of this type."""
        path = normalize(folder)
        return any(
            is_under(path, normalize(location))
            for library in self.libraries
            if library.type == plex_type
            for location in library.locations
        )

    def library_ids(self, plex_type: str) -> list[str]:
        return [library.id for library in self.libraries if library.type == plex_type]


@dataclass(frozen=True)
class TmdbFacts:
    """What TMDB says of the two titles of a disputed movie: the official runtime of Plex's (its
    Radarr runtime is known already), and whether either id has vanished from TMDB."""

    plex_runtime: int | None = None
    manager_gone: bool = False
    plex_gone: bool = False
    plex_overview: str | None = None  # what the AI reads of Plex's title (#43)


@dataclass(frozen=True)
class Owner:
    """The Radarr movie or Sonarr series a folder belongs to."""

    id: int
    title: str
    year: int | None = None


@dataclass(frozen=True)
class Chain:
    item: ManagerItem
    request: RequestRef | None
    plex_folder: str  # the manager folder, as Plex sees it
    mapping: Mapping | None
    plex_items: tuple[PlexItem, ...]
    in_watched_library: bool
    libraries: tuple[str, ...]  # the watched libraries of the item's kind
    seerr: SeerrMedia | None = None  # the title in Seerr, available, with or without its Plex link
    tmdb: TmdbFacts | None = None  # what TMDB says of both titles, for a disputed movie
    ai_pick: str | None = None  # the AI's word on which title the file is: manager | plex (#43)
    owners: dict[str, Owner] | None = None  # Radarr/Sonarr folders as Plex sees them (merged items)


@dataclass(frozen=True)
class Outcome:
    kind: str
    request_mismatch: bool
    facts: dict[str, Any]


def build_chain(
    item: ManagerItem,
    request: RequestRef | None,
    index: LibraryIndex,
    mappings: Iterable[Mapping],
    seerr: SeerrMedia | None = None,
) -> Chain:
    plex_type = PLEX_TYPE[item.kind]
    plex_folder, mapping = translate(item.folder, mappings, to="plex")
    return Chain(
        item=item,
        request=request,
        plex_folder=plex_folder,
        mapping=mapping,
        plex_items=index.items_in(plex_folder, plex_type),
        in_watched_library=index.covers(plex_folder, plex_type),
        libraries=tuple(index.library_ids(plex_type)),
        seerr=seerr,
    )


def _compared(kind: str, manager: ExternalIds, plex: ExternalIds) -> list[dict[str, Any]]:
    """The id kinds both sides carry, with whether they agree."""
    rows = []
    for key in ID_KINDS[kind]:
        ours, theirs = getattr(manager, key), getattr(plex, key)
        if ours is not None and theirs is not None:
            equal = str(ours).casefold() == str(theirs).casefold()
            rows.append({"kind": key, "manager": ours, "plex": theirs, "equal": equal})
    return rows


def compare(chain: Chain) -> Outcome:
    item = chain.item
    folder = normalize(chain.plex_folder)
    facts: dict[str, Any] = {
        "manager": item.as_dict(),
        "request": chain.request.as_dict() if chain.request else None,
        "plex_folder": folder,
        "mapping": chain.mapping.as_dict() if chain.mapping else None,
        "libraries": list(chain.libraries),
        "plex_items": [item_dict(i) for i in chain.plex_items],
        "compared": [],
        "reason": None,
        "seerr": seerr_fact(chain.seerr),
    }
    mismatch = bool(
        chain.request is not None and item.ids.tmdb is not None and chain.request.tmdb_id != item.ids.tmdb
    )

    def done(kind: str, reason: str | None = None) -> Outcome:
        facts["reason"] = reason
        return Outcome(kind, mismatch, facts)

    if not chain.plex_items:
        if chain.in_watched_library:
            return done(NOT_IN_PLEX)
        return done(FOLDER_NOT_FOUND, "outside_watched_libraries")
    if len(chain.plex_items) > 1:
        return done(SPLIT)
    (plex,) = chain.plex_items
    others = [f for f in (normalize(f) for f in plex.folders) if not is_under(f, folder)]
    requested = chain.request is not None and chain.request.tmdb_id == item.ids.tmdb
    tmdb = chain.tmdb or TmdbFacts()
    if others:
        facts["other_folders"] = others
        contested = disputed(item, plex)
        if contested:  # the file of this folder joined another title's item
            facts["judge"] = judge_items(
                item, plex, tmdb, requested=requested, merged=True, ai_pick=chain.ai_pick
            ).as_dict()
        if chain.owners is not None:
            facts["merge"] = merge_facts(others, chain.owners, contested, facts.get("judge"))
        return done(MERGED)
    if plex.unmatched:
        return done(UNMATCHED)
    facts["compared"] = _compared(item.kind, item.ids, plex.ids)
    if not facts["compared"]:
        return done(CANNOT_VERIFY, TITLES_AGREE if titles_agree(item, plex) else "no_shared_id_kind")
    if any(row["equal"] for row in facts["compared"]):
        return done(CORRECT)
    facts["judge"] = judge_items(item, plex, tmdb, requested=requested, ai_pick=chain.ai_pick).as_dict()
    return done(WRONG_MATCH)


# Why Plex holds this folder in another title's item (#43), and so what settles it
STRAY = "stray"  # another folder is no Radarr/Sonarr item's: a leftover copy to delete
FILE_OF_OTHER = "file_of_other"  # this folder's file is the other title: Radarr/Sonarr hold the wrong one
PLEX_MERGED = "plex_merged"  # two titles, each in its own folder, merged by Plex: split it in Plex
JOINED_BY = "joined_by"  # Plex shows this title; another item's folder joined it: settled on that item


def owner_of(folder: str, owners: dict[str, Owner]) -> Owner | None:
    """The Radarr/Sonarr item whose folder this is, or holds it."""
    path = normalize(folder)
    if path in owners:
        return owners[path]
    return next((o for f, o in owners.items() if is_under(path, f)), None)


def merge_facts(
    others: list[str], owners: dict[str, Owner], contested: bool, judged: dict[str, Any] | None
) -> dict[str, Any]:
    """What a merged item holds besides this folder, and why: a folder no Radarr/Sonarr item owns
    is a leftover copy; otherwise the evidence says whether this folder's file is the other title
    (fix Radarr/Sonarr) or Plex joined two titles (split it); when Plex shows this very title, the
    other folder's own check settles it."""
    listed: list[dict[str, Any]] = []
    for folder in others:
        owner = owner_of(folder, owners)
        listed.append(
            {
                "folder": folder,
                "owner": {"id": owner.id, "title": owner.title, "year": owner.year} if owner else None,
            }
        )
    if any(o["owner"] is None for o in listed):
        cause = STRAY
    elif not contested:
        cause = JOINED_BY
    elif stored_verdict(judged) == MANAGER_WRONG:
        cause = FILE_OF_OTHER
    else:
        cause = PLEX_MERGED
    return {"cause": cause, "others": listed}


TITLES_AGREE = "titles_agree"  # no id to compare, but the same title and year: probably right


def titles_agree(item: ManagerItem, plex: PlexItem) -> bool:
    """Plex's title is Radarr/Sonarr's (or one of its other titles), and the years agree within one
    (a release date across new year): with no id to compare, the match is probably right."""
    theirs = normalize_title(plex.title or "")
    ours = {normalize_title(t) for t in (item.title, *item.other_titles)}
    years = item.year is None or plex.year is None or abs(item.year - plex.year) <= 1
    return bool(theirs) and theirs in ours and years


def seerr_fact(media: SeerrMedia | None) -> dict[str, Any] | None:
    """What Seerr says of the title: available (or partly), and whether its Plex link exists (#40)."""
    return {"status": media.status, "plex_linked": media.plex_linked} if media else None


def disputed(item: ManagerItem, plex: PlexItem) -> bool:
    """Both sides carry ids of a same kind, and none agree: they name different titles."""
    rows = _compared(item.kind, item.ids, plex.ids)
    return bool(rows) and not any(row["equal"] for row in rows)


def judge_items(
    item: ManagerItem,
    plex: PlexItem,
    tmdb: TmdbFacts | None = None,
    *,
    requested: bool = False,
    merged: bool = False,
    ai_pick: str | None = None,
) -> Judgement:
    """Which side is wrong: the file length (Radarr's media info, else Plex's) against each title's
    runtime, the title and year in the file's name, the folder name and the request. Series: the
    folder name and the request only. A merged item holds other files too: only Radarr's own file
    tells anything. TMDB adds the runtime of Plex's title and whether an id has vanished."""
    tmdb = tmdb or TmdbFacts()
    movie = item.kind == MOVIE
    file_s = item.file_s
    if file_s is None and plex.duration_ms and not merged:
        file_s = round(plex.duration_ms / 1000)
    file_name = item.file_name or (plex.files[0] if plex.files and not merged else None)
    return judge(
        folder=item.folder,
        manager_title=item.title,
        other_titles=item.other_titles,
        plex_title=plex.title,
        file_s=file_s if movie else None,
        manager_runtime=item.runtime if movie else None,
        plex_runtime=tmdb.plex_runtime if movie else None,
        requested_manager=requested,
        file_name=file_name if movie else None,
        manager_year=item.year if movie else None,
        plex_year=plex.year if movie else None,
        manager_gone=tmdb.manager_gone and movie,
        plex_gone=tmdb.plex_gone and movie,
        ai_pick=ai_pick,
    )
