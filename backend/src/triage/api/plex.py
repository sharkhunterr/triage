"""The Plex match check API (contracts/http-api.md — Settings & connections, Plex tab)."""

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Path, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, case, func, or_, select

from triage.adapters.types import ExternalIds, PlexItem, ServiceError
from triage.api.deps import AdaptersDep, Db, Owner, Settings, State
from triage.api.media import FramesOut, frames_of
from triage.api.settings import ServiceUnavailable
from triage.core import clock
from triage.core.errors import Conflict, Forbidden, NotFound
from triage.core.settings import PathMapping
from triage.domain import match_check as mc
from triage.domain.classify import tmdb_details
from triage.domain.health import naming_tips
from triage.domain.match_judge import MANAGER_WRONG, confidence_of, stored_confidence, stored_verdict
from triage.domain.paths import Mapping, normalize, translate
from triage.models import MatchCheck, MatchScan, MovieRef, PlexCorrection, RadarrReplacement
from triage.models.base import UTCDateTime
from triage.worker import match_scan, queue
from triage.worker.match import CLOSED, IGNORED, OPEN, enqueue_check, tmdb_gone
from triage.worker.match_fix import (
    APPLIED,
    OWNER,
    TRIAGE,
    UNDONE,
    block_auto_fix,
    candidates,
    enqueue_fix,
    enqueue_undo,
    fixable,
)
from triage.worker.match_replace import enqueue_replace
from triage.worker.match_replace import enqueue_undo as enqueue_replace_undo
from triage.worker.match_split import enqueue_split, split_allowed, splittable
from triage.worker.plex_index import load_index, server_id

router = APIRouter(tags=["plex"], dependencies=[Owner])
log = logging.getLogger(__name__)


# ---------------------------------------------------------------------- libraries and path mapping
class PlexLibraryOut(BaseModel):
    id: str
    title: str
    type: str  # movie | show
    agent: str
    watched: bool


class MappingOut(BaseModel):
    plex_prefix: str
    manager_prefix: str


class PreviewItem(BaseModel):
    rating_key: str
    title: str
    year: int | None
    library_id: str


class PreviewBody(BaseModel):
    manager: Literal["radarr", "sonarr"]
    # a Radarr/Sonarr folder; none: one of the manager's items is the example
    path: str | None = Field(None, max_length=1000)
    path_mappings: list[PathMapping] | None = Field(None, max_length=50)  # being edited; none: the saved ones


class PreviewOut(BaseModel):
    path: str | None
    plex_path: str | None
    manager_path: str | None
    mapping: MappingOut | None
    plex_item: PreviewItem | None


@router.get("/plex/libraries", response_model=list[PlexLibraryOut])
async def plex_libraries(settings: Settings, adapters: AdaptersDep) -> list[PlexLibraryOut]:
    if adapters.plex is None:
        raise ServiceUnavailable("Connect Plex first", code="plex_not_configured")
    chosen = set(settings.plex.libraries)
    return [
        PlexLibraryOut(
            id=lib.id, title=lib.title, type=lib.type, agent=lib.agent, watched=not chosen or lib.id in chosen
        )
        for lib in await adapters.plex.libraries()
    ]


async def _example(body: PreviewBody, adapters: AdaptersDep) -> str | None:
    """One folder of the manager, to show the mapping on a real case."""
    if body.manager == "radarr":
        if adapters.radarr is None:
            raise ServiceUnavailable("Connect Radarr first", code="radarr_not_configured")
        paths = [m.path for m in await adapters.radarr.movies()]
    else:
        if adapters.sonarr is None:
            raise ServiceUnavailable("Connect Sonarr first", code="sonarr_not_configured")
        paths = [s.path for s in await adapters.sonarr.series_list()]
    return next((p for p in sorted(p for p in paths if p)), None)


@router.post("/plex/path-preview", response_model=PreviewOut)
async def path_preview(body: PreviewBody, settings: Settings, adapters: AdaptersDep) -> PreviewOut:
    """A Radarr/Sonarr folder translated to Plex and back, and the Plex item found there, if any."""
    if adapters.plex is None:
        raise ServiceUnavailable("Connect Plex first", code="plex_not_configured")
    path = normalize(body.path) if body.path and body.path.strip() else await _example(body, adapters)
    if not path:
        return PreviewOut(path=None, plex_path=None, manager_path=None, mapping=None, plex_item=None)
    source = body.path_mappings if body.path_mappings is not None else settings.path_mappings
    mappings = [Mapping(m.plex_prefix, m.manager_prefix) for m in source]
    plex_path, mapping = translate(path, mappings, to="plex")
    manager_path, _ = translate(plex_path, mappings, to="manager")
    kind = mc.MOVIE if body.manager == "radarr" else mc.SERIES
    index, _ = await load_index(adapters.plex, settings, mc.PLEX_TYPE[kind], max_age=None)
    found = next(iter(index.items_in(plex_path, mc.PLEX_TYPE[kind])), None)
    return PreviewOut(
        path=path,
        plex_path=plex_path,
        manager_path=manager_path,
        mapping=MappingOut(**mapping.as_dict()) if mapping else None,
        plex_item=(
            PreviewItem(
                rating_key=found.rating_key, title=found.title, year=found.year, library_id=found.library_id
            )
            if found
            else None
        ),
    )


# ---------------------------------------------------------------------- the Plex tab
OutcomeFilter = Literal[
    "correct",
    "wrong_match",
    "unmatched",
    "not_in_plex",
    "folder_not_found",
    "merged",
    "split",
    "cannot_verify",
    "waiting",
    "request_mismatch",  # not an outcome: Radarr is not what was requested
]

# Problems first (FR-014), then what cannot be decided, then what waits for Plex.
_PRIORITY = case(
    (MatchCheck.outcome == mc.WRONG_MATCH, 0),
    (MatchCheck.outcome == mc.UNMATCHED, 1),
    (MatchCheck.outcome == mc.MERGED, 2),
    (MatchCheck.outcome == mc.SPLIT, 3),
    (MatchCheck.request_mismatch.is_(True), 4),
    (MatchCheck.outcome == mc.FOLDER_NOT_FOUND, 5),
    (MatchCheck.outcome == mc.CANNOT_VERIFY, 6),
    (MatchCheck.outcome == mc.NOT_IN_PLEX, 7),
    (MatchCheck.outcome == mc.WAITING, 8),
    else_=9,
)
CURRENT = MatchCheck.superseded_by.is_(None)
# a correct match, and what Plex has not picked up yet, are counted, never listed — unless Radarr is
# not what was requested
LISTABLE = or_(MatchCheck.outcome.notin_((mc.CORRECT, *mc.PENDING)), MatchCheck.request_mismatch.is_(True))


class IdsOut(BaseModel):
    tmdb: int | None = None
    imdb: str | None = None
    tvdb: int | None = None


class ExpectedOut(BaseModel):
    title: str
    year: int | None
    ids: IdsOut


class PlexSideOut(BaseModel):
    rating_key: str
    library_id: str | None = None
    title: str | None = None
    year: int | None = None
    guid: str | None = None


class PlexItemOut(PlexSideOut):
    ids: IdsOut
    folders: list[str]


class RequestOut(BaseModel):
    tmdb_id: int
    title: str | None = None
    requested_by: str | None = None
    requested_at: datetime | None = None


class CorrectionOut(BaseModel):
    id: int
    actor: str
    action: str = "match"  # match | split (#43)
    state: str
    previous_title: str
    previous_year: int | None
    new_title: str | None
    new_year: int | None
    error: str | None
    created_at: datetime
    undone_at: datetime | None


class ReplacementOut(BaseModel):
    """A wrong title replaced in Radarr by the right one, files kept (#49)."""

    id: int
    actor: str
    state: str
    old_title: str
    old_year: int | None
    new_title: str | None
    new_year: int | None
    new_tmdb_id: int
    error: str | None
    created_at: datetime
    undone_at: datetime | None


class CheckSummary(BaseModel):
    id: int
    kind: str  # movie | series
    manager_id: int
    title: str
    year: int | None
    outcome: str
    request_mismatch: bool
    problem: bool  # something the owner has to settle
    state: str  # open | fixed | closed | ignored
    trigger: str
    checked_at: datetime
    expected: ExpectedOut
    plex: PlexSideOut | None  # the Plex item (the first one when several)
    plex_count: int
    plex_web_url: str | None
    verdict: str | None  # a wrong match: which side the evidence says is wrong (#38)
    confidence: float | None = None  # how sure that verdict is, 0.5 to 1 (#43)
    owner_verdict: str | None = None  # manager_wrong: the owner said Radarr/Sonarr is wrong (#43)
    ai_pick: str | None = None  # the AI's word on which title the file is: manager | plex | unsure
    merge_cause: str | None = None  # merged: stray | file_of_other | plex_merged | joined_by (#43)
    can_split: bool = False  # merged: Plex joined two titles, and the mode allows the split
    manager_web_url: str | None = None  # the item in Radarr's or Sonarr's web interface
    poster_url: str | None  # the Radarr/Sonarr poster, as of the check (#39)


class MergedWithOut(BaseModel):
    """Another folder Plex put in this item: whose it is in Radarr/Sonarr, and its own check."""

    folder: str
    title: str | None = None
    year: int | None = None
    check_id: int | None = None


class CheckDetail(CheckSummary):
    merged_with: list[MergedWithOut] = []
    manager_folder: str
    plex_folder: str | None
    mapping: MappingOut | None
    request: RequestOut | None
    plex_items: list[PlexItemOut]
    facts: dict[str, Any]
    corrections: list[CorrectionOut]
    replacements: list[ReplacementOut] = []  # in Radarr (#49)
    actions: list[str]  # recheck, ignore, open_in_plex, fix — what the owner may do now
    auto_fix_blocked: bool
    superseded_by: int | None


class ChecksPage(BaseModel):
    items: list[CheckSummary]
    total: int
    page: int
    size: int
    counts_by_outcome: dict[str, int]  # the current checks of every state, correct included


class Queued(BaseModel):
    queued: bool  # false: a check was already on its way (brought forward)


class PlexSummary(BaseModel):
    enabled: bool
    plex_configured: bool
    correction_mode: str
    open_problems: int
    waiting: int
    auto_fixed: int  # corrections Triage made alone in the last 7 days (US4)
    last_check_at: datetime | None


def _ids(value: object) -> IdsOut:
    return IdsOut.model_validate(value) if isinstance(value, dict) else IdsOut()


def _plex_side(item: dict[str, Any]) -> PlexSideOut:
    return PlexSideOut(
        rating_key=str(item.get("rating_key")),
        library_id=item.get("library_id"),
        title=item.get("title"),
        year=item.get("year"),
        guid=item.get("guid"),
    )


async def _links(settings: Settings, adapters: AdaptersDep) -> Callable[[str], str] | None:
    """How to open an item in Plex — none while Plex is not connected or does not answer."""
    plex = adapters.plex
    if plex is None:
        return None
    machine = await server_id(plex, settings)
    if machine is None:
        return None
    return lambda rating_key: plex.web_url(rating_key, machine)


def _manager_web(settings: Settings) -> Callable[[MatchCheck], str | None]:
    """Where the owner opens a check's item in Radarr (/movie/<tmdb id>) or Sonarr (/series/<slug>)."""

    def url(check: MatchCheck) -> str | None:
        base = (settings.radarr.url if check.kind == mc.MOVIE else settings.sonarr.url).rstrip("/")
        manager = (check.facts or {}).get("manager")
        slug = manager.get("web_slug") if isinstance(manager, dict) else None
        if not slug and check.kind == mc.MOVIE:
            slug = (check.manager_ids or {}).get("tmdb")
        if not slug or not base.startswith(("http://", "https://")):
            return None
        return f"{base}/{'movie' if check.kind == mc.MOVIE else 'series'}/{slug}"

    return url


def _summary(
    check: MatchCheck,
    link: Callable[[str], str] | None,
    manager_web: Callable[[MatchCheck], str | None] | None = None,
    settings: Settings | None = None,
) -> CheckSummary:
    items = [i for i in check.plex_items if isinstance(i, dict) and i.get("rating_key") is not None]
    first = _plex_side(items[0]) if items else None
    return CheckSummary(
        id=check.id,
        kind=check.kind,
        manager_id=check.manager_id,
        title=check.manager_title,
        year=check.manager_year,
        outcome=check.outcome,
        request_mismatch=check.request_mismatch,
        problem=check.outcome in mc.PROBLEMS or check.request_mismatch,
        state=check.state,
        trigger=check.trigger,
        checked_at=check.checked_at,
        expected=ExpectedOut(title=check.manager_title, year=check.manager_year, ids=_ids(check.manager_ids)),
        plex=first,
        plex_count=len(items),
        plex_web_url=link(first.rating_key) if link and first else None,
        verdict=_verdict(check.facts),
        confidence=stored_confidence((check.facts or {}).get("judge")),
        owner_verdict=(check.facts or {}).get("owner_verdict"),
        ai_pick=_ai_pick(check.facts),
        merge_cause=_merge(check.facts).get("cause"),
        can_split=bool(settings and split_allowed(check, settings)),
        manager_web_url=manager_web(check) if manager_web else None,
        poster_url=_https(_manager_poster(check.facts)),
    )


def _merge(facts: object) -> dict[str, Any]:
    merge = facts.get("merge") if isinstance(facts, dict) else None
    return merge if isinstance(merge, dict) else {}


def _ai_pick(facts: object) -> str | None:
    ai = facts.get("ai") if isinstance(facts, dict) else None
    pick = ai.get("pick") if isinstance(ai, dict) else None
    return str(pick) if pick in ("manager", "plex", "unsure") else None


def _manager_poster(facts: object) -> str | None:
    manager = facts.get("manager") if isinstance(facts, dict) else None
    poster = manager.get("poster_url") if isinstance(manager, dict) else None
    return str(poster) if poster else None


def _verdict(facts: object) -> str | None:
    """The stored judgement, weighed again from its reasons (the rule may have changed since)."""
    judged = facts.get("judge") if isinstance(facts, dict) else None
    return stored_verdict(judged)


def _actions(check: MatchCheck, settings: Settings, web_url: str | None) -> list[str]:
    actions = ["recheck"]
    if check.state == OPEN:
        actions.append("ignore")
    if web_url:
        actions.append("open_in_plex")
    if settings.match_check.correction_mode != "report" and fixable(check):
        actions.append("fix")
        if check.kind == mc.MOVIE:
            actions.append("define")
    if (
        settings.match_check.correction_mode != "report"
        and check.kind == mc.MOVIE
        # open, or put aside by the owner as Radarr's mistake (#49)
        and (check.state == OPEN or (check.facts or {}).get("owner_verdict") == MANAGER_WRONG)
        and check.outcome in mc.JUDGED
        and check.superseded_by is None
    ):
        actions.append("replace")
    if split_allowed(check, settings):
        actions.append("split")
    return actions


async def _check(db: Db, check_id: int) -> MatchCheck:
    check = await db.get(MatchCheck, check_id)
    if check is None:
        raise NotFound("Unknown check")
    return check


@router.get("/plex/checks", response_model=ChecksPage)
async def list_checks(
    db: Db,
    settings: Settings,
    adapters: AdaptersDep,
    outcome: Annotated[list[OutcomeFilter] | None, Query()] = None,
    kind: Literal["movie", "series"] | None = None,
    state: Literal["open", "fixed", "closed", "ignored"] = "open",
    scan: int | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=12, le=96)] = 24,
) -> ChecksPage:
    """The current check of each movie and series, problems first, a page at a time."""
    scope: list[ColumnElement[bool]] = [CURRENT] if kind is None else [CURRENT, MatchCheck.kind == kind]
    if scan is not None:
        scope.append(MatchCheck.scan_id == scan)  # one scan's results
    rows = await db.execute(
        select(MatchCheck.outcome, func.count()).where(*scope).group_by(MatchCheck.outcome)
    )
    counts = {str(name): int(n) for name, n in rows.tuples().all()}
    mismatched = await db.scalar(select(func.count()).where(*scope, MatchCheck.request_mismatch.is_(True)))
    if mismatched:
        counts["request_mismatch"] = int(mismatched)

    where = [*scope, MatchCheck.state == state, LISTABLE]
    if outcome:
        real = [o for o in outcome if o != "request_mismatch"]
        wanted = [MatchCheck.outcome.in_(real)] if real else []
        if "request_mismatch" in outcome:
            wanted.append(MatchCheck.request_mismatch.is_(True))
        where.append(or_(*wanted))
    total = int(await db.scalar(select(func.count()).where(*where)) or 0)
    page = min(page, max(1, -(-total // size)))
    checks = await db.scalars(
        select(MatchCheck)
        .where(*where)
        .order_by(_PRIORITY, MatchCheck.checked_at.desc(), MatchCheck.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    link = await _links(settings, adapters)
    return ChecksPage(
        items=[_summary(c, link, _manager_web(settings), settings) for c in checks],
        total=total,
        page=page,
        size=size,
        counts_by_outcome=counts,
    )


@router.get("/plex/checks/{check_id}", response_model=CheckDetail)
async def get_check(check_id: int, db: Db, settings: Settings, adapters: AdaptersDep) -> CheckDetail:
    """A check with its whole chain: request, Radarr/Sonarr item, Plex item(s), and the facts."""
    check = await _check(db, check_id)
    summary = _summary(check, await _links(settings, adapters), _manager_web(settings), settings)
    facts = check.facts or {}
    mapping = facts.get("mapping")
    request = check.request
    corrections = await db.scalars(
        select(PlexCorrection).where(PlexCorrection.match_check_id == check.id).order_by(PlexCorrection.id)
    )
    items = [i for i in check.plex_items if isinstance(i, dict) and i.get("rating_key") is not None]
    merged_with: list[MergedWithOut] = []
    for other in _merge(facts).get("others") or []:
        owner = other.get("owner") if isinstance(other, dict) else None
        found = None
        if isinstance(owner, dict) and isinstance(owner.get("id"), int):
            found = await db.scalar(
                select(MatchCheck.id).where(
                    MatchCheck.kind == check.kind, MatchCheck.manager_id == owner["id"], CURRENT
                )
            )
        merged_with.append(
            MergedWithOut(
                folder=str(other.get("folder") or ""),
                title=owner.get("title") if isinstance(owner, dict) else None,
                year=owner.get("year") if isinstance(owner, dict) else None,
                check_id=found,
            )
        )
    return CheckDetail(
        **summary.model_dump(),
        merged_with=merged_with,
        manager_folder=check.manager_folder,
        plex_folder=facts.get("plex_folder"),
        mapping=MappingOut(**mapping) if isinstance(mapping, dict) else None,
        request=RequestOut.model_validate(request) if isinstance(request, dict) else None,
        plex_items=[
            PlexItemOut(
                **_plex_side(i).model_dump(),
                ids=_ids(i.get("ids")),
                folders=[str(f) for f in i.get("folders") or []],
            )
            for i in items
        ],
        facts=facts,
        corrections=[CorrectionOut.model_validate(c, from_attributes=True) for c in corrections],
        replacements=[
            ReplacementOut.model_validate(r, from_attributes=True)
            for r in await db.scalars(
                select(RadarrReplacement)
                .where(RadarrReplacement.match_check_id == check.id)
                .order_by(RadarrReplacement.id)
            )
        ],
        actions=_actions(check, settings, summary.plex_web_url),
        auto_fix_blocked=check.auto_fix_blocked,
        superseded_by=check.superseded_by,
    )


class SideOut(BaseModel):
    """One side of a check as its app describes it: what the owner recognises a title by."""

    title: str | None = None
    year: int | None = None
    poster_url: str | None = None  # Plex: Triage's own poster address, never Plex's
    overview: str | None = None
    runtime: int | None = None  # minutes, the official runtime of the title (TMDB)
    files: list[str] = []
    ids: IdsOut = IdsOut()


class RequestSideOut(SideOut):
    """What was asked for in the request portal, as TMDB describes it."""

    requested_by: str | None = None
    requested_at: datetime | None = None


class SidesOut(BaseModel):
    request: RequestSideOut | None  # movies only: the portal is read for movies
    manager: SideOut
    plex: SideOut | None
    folder: str
    file_s: int | None  # the real length of the file, seconds
    verdict: str | None  # manager_wrong | plex_wrong — wrong matches and merged titles only
    confidence: float | None = None  # how sure that verdict is (#43)
    reasons: list[str]
    unavailable: list[str]  # the services that did not answer: their side is what was stored


@router.get("/plex/checks/{check_id}/sides", response_model=SidesOut)
async def check_sides(check_id: int, db: Db, adapters: AdaptersDep) -> SidesOut:
    """Both sides of a check read afresh — posters, overviews, runtimes, files — and, for a wrong
    match or two titles merged, which side the evidence says is wrong. Reads only; a service down
    falls back to what the check stored."""
    check = await _check(db, check_id)
    unavailable: list[str] = []
    stored_ids = _ids(check.manager_ids)
    manager = SideOut(
        title=check.manager_title,
        year=check.manager_year,
        poster_url=_https(_manager_poster(check.facts)),
        ids=stored_ids,
    )
    target = mc.ManagerItem(
        check.kind,
        check.manager_id,
        check.manager_title,
        check.manager_year,
        ExternalIds(**stored_ids.model_dump()),
        check.manager_folder,
    )
    try:
        if check.kind == mc.MOVIE and adapters.radarr is not None:
            movie = await adapters.radarr.movie(check.manager_id)
            if movie is not None:
                manager = SideOut(
                    title=movie.title,
                    year=movie.year,
                    poster_url=_https(movie.poster_url),
                    overview=movie.overview,
                    runtime=movie.runtime,
                    files=[movie.file_name] if movie.file_name else [],
                    ids=IdsOut(tmdb=movie.tmdb_id, imdb=movie.imdb_id),
                )
                target = replace(
                    target,
                    title=movie.title,
                    runtime=movie.runtime,
                    file_s=movie.file_runtime_s,
                    file_name=movie.file_name,
                    other_titles=movie.other_titles,
                )
        elif check.kind == mc.SERIES and adapters.sonarr is not None:
            series = await adapters.sonarr.series(check.manager_id)
            if series is not None:
                manager = SideOut(
                    title=series.title,
                    year=series.year,
                    poster_url=_https(series.poster_url),
                    overview=series.overview,
                    runtime=series.runtime,
                    ids=IdsOut(tmdb=series.tmdb_id, imdb=series.imdb_id, tvdb=series.tvdb_id),
                )
                target = replace(target, title=series.title, runtime=series.runtime)
    except ServiceError as exc:
        unavailable.append(exc.service)

    stored = next((i for i in check.plex_items if isinstance(i, dict) and i.get("rating_key")), None)
    plex_side: SideOut | None = None
    plex_item: PlexItem | None = None
    if stored is not None:
        plex_side = SideOut(title=stored.get("title"), year=stored.get("year"), ids=_ids(stored.get("ids")))
        if adapters.plex is not None:
            try:
                plex_item = await adapters.plex.item(str(stored["rating_key"]))
            except ServiceError as exc:
                unavailable.append(exc.service)
        if plex_item is not None:
            plex_side = SideOut(
                title=plex_item.title,
                year=plex_item.year,
                poster_url=f"/api/v1/plex/items/{plex_item.rating_key}/poster" if plex_item.thumb else None,
                overview=plex_item.summary,
                files=list(plex_item.files),
                ids=IdsOut(**plex_item.ids.as_dict()),
            )
    plex_runtime, plex_gone = None, False
    if check.kind == mc.MOVIE and plex_side is not None and plex_side.ids.tmdb and adapters.tmdb is not None:
        try:
            details = await adapters.tmdb.details(plex_side.ids.tmdb)
            plex_runtime = details.runtime
            if plex_side.poster_url is None:
                plex_side.poster_url = details.poster_url
        except ServiceError as exc:
            plex_gone = exc.missing  # TMDB no longer knows Plex's title: an answer, not an outage
            if not exc.missing:
                unavailable.append(exc.service)
    if plex_side is not None:
        plex_side.runtime = plex_runtime
    request_side = await _request_side(db, adapters, check, manager, unavailable)

    judged = None
    merged = check.outcome == mc.MERGED
    if plex_item is not None and (
        check.outcome == mc.WRONG_MATCH or (merged and mc.disputed(target, plex_item))
    ):
        request = check.request if isinstance(check.request, dict) else {}
        requested = bool(target.ids.tmdb) and request.get("tmdb_id") == target.ids.tmdb
        manager_gone = (
            target.kind == mc.MOVIE
            and adapters.tmdb is not None
            and bool(target.ids.tmdb)
            and await tmdb_gone(adapters.tmdb, target.ids.tmdb or 0)
        )
        facts = mc.TmdbFacts(plex_runtime=plex_runtime, manager_gone=manager_gone, plex_gone=plex_gone)
        ai = (check.facts or {}).get("ai")
        pick = ai.get("pick") if isinstance(ai, dict) and ai.get("pick") in ("manager", "plex") else None
        judged = mc.judge_items(target, plex_item, facts, requested=requested, merged=merged, ai_pick=pick)
    file_s = target.file_s
    if file_s is None and plex_item is not None and plex_item.duration_ms and not merged:
        file_s = round(plex_item.duration_ms / 1000)  # a merged item's length is not this file's
    stored_judge = (check.facts or {}).get("judge") if check.outcome in mc.JUDGED else None
    return SidesOut(
        request=request_side,
        manager=manager,
        plex=plex_side,
        folder=check.manager_folder,
        file_s=file_s if check.kind == mc.MOVIE else None,
        verdict=judged.verdict if judged else _verdict(check.facts) if stored_judge else None,
        confidence=confidence_of(judged.reasons) if judged else stored_confidence(stored_judge),
        reasons=list(judged.reasons) if judged else list((stored_judge or {}).get("reasons") or []),
        unavailable=list(dict.fromkeys(unavailable)),
    )


async def _request_side(
    db: Db, adapters: AdaptersDep, check: MatchCheck, manager: SideOut, unavailable: list[str]
) -> RequestSideOut | None:
    """The first link of the chain: the title asked for in the portal. The check stored its TMDB id
    and who asked; the movie's record knows when (and who, when the check found no request because
    the portal was down: then it is the Radarr movie that was asked for). TMDB tells the rest."""
    if check.kind != mc.MOVIE:
        return None
    stored = check.request if isinstance(check.request, dict) else {}
    ref = await db.get(MovieRef, check.manager_id)
    tmdb_id = stored.get("tmdb_id") if isinstance(stored.get("tmdb_id"), int) else None
    if tmdb_id is None and ref is not None and ref.requested_by and manager.ids.tmdb:
        tmdb_id = manager.ids.tmdb
    if tmdb_id is None:
        return None
    same = tmdb_id == manager.ids.tmdb
    side = RequestSideOut(
        title=stored.get("title") or (manager.title if same else None),
        year=manager.year if same else None,
        ids=IdsOut(tmdb=tmdb_id),
        requested_by=stored.get("requested_by") or (ref.requested_by if ref and same else None),
        requested_at=_when(stored.get("requested_at")) or (ref.requested_at if ref and same else None),
    )
    if adapters.tmdb is not None:
        try:
            details = await adapters.tmdb.details(tmdb_id)
        except ServiceError as exc:
            unavailable.append(exc.service)
        else:
            side.title = details.title or side.title
            side.year = details.year or side.year
            side.poster_url = _https(details.poster_url)
            side.overview = details.overview
            side.runtime = details.runtime
    if side.poster_url is None and same:
        side.poster_url = manager.poster_url
    return side


def _when(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _https(url: str | None) -> str | None:
    """Only web addresses go to the browser (a poster address comes from another app)."""
    return url if url and url.startswith("https://") else None


@router.get("/plex/checks/{check_id}/frames", response_model=FramesOut)
async def check_frames(
    check_id: int, db: Db, settings: Settings, adapters: AdaptersDep, state: State
) -> FramesOut:
    """Still images of the file of a Plex problem (#44), to see which title it really is."""
    check = await _check(db, check_id)
    items = [i for i in check.plex_items if isinstance(i, dict) and i.get("rating_key") is not None]
    if len(items) != 1 or check.outcome not in mc.PROBLEMS:
        return FramesOut(frames=[])
    folder = (check.facts or {}).get("plex_folder")
    return await frames_of(
        adapters, settings, state, str(items[0]["rating_key"]), folder if isinstance(folder, str) else None
    )


@router.get("/plex/items/{rating_key}/poster", response_class=Response)
async def plex_poster(
    rating_key: Annotated[str, Path(pattern=r"^[0-9]{1,12}$")], adapters: AdaptersDep
) -> Response:
    """A Plex item's poster, read by Triage so that the Plex token never reaches the browser."""
    if adapters.plex is None:
        raise NotFound("Plex is not connected")
    try:
        found = await adapters.plex.poster(rating_key)
    except ServiceError as exc:
        raise ServiceUnavailable(f"{exc.service}: {exc.message}") from exc
    if found is None:
        raise NotFound("No poster")
    content, media_type = found
    return Response(content, media_type=media_type, headers={"Cache-Control": "private, max-age=86400"})


@router.post("/plex/checks/{check_id}/recheck", status_code=202, response_model=Queued)
async def recheck(check_id: int, db: Db, settings: Settings, state: State) -> Queued:
    """Check this movie or series again now (FR-012), reading Plex afresh."""
    check = await _check(db, check_id)
    item = await enqueue_check(db, settings, check.kind, check.manager_id, "recheck")
    await db.commit()
    state.worker.wake()
    log.info("plex match re-check asked", extra={"match_check_id": check.id, "queued": item is not None})
    return Queued(queued=item is not None)


@router.post("/plex/checks/{check_id}/ignore", response_model=CheckSummary)
async def ignore(check_id: int, db: Db, settings: Settings, adapters: AdaptersDep) -> CheckSummary:
    """The owner dismisses an open problem: it leaves the list, its facts are kept."""
    check = await _check(db, check_id)
    if check.state != OPEN:
        raise Conflict("Only an open problem can be ignored", code="not_open")
    check.state = IGNORED
    await db.commit()
    log.info("plex match problem ignored", extra={"match_check_id": check.id, "outcome": check.outcome})
    return _summary(check, await _links(settings, adapters), _manager_web(settings), settings)


@router.post("/plex/checks/{check_id}/manager-wrong", response_model=CheckSummary)
async def manager_wrong(check_id: int, db: Db, settings: Settings, adapters: AdaptersDep) -> CheckSummary:
    """The owner says Radarr/Sonarr holds the wrong title (#43). Triage never writes there: the
    problem leaves the list, marked to fix in Radarr/Sonarr, and comes back if a later check finds
    something else than what was dismissed."""
    check = await _check(db, check_id)
    if check.state != OPEN or check.outcome not in mc.JUDGED:
        raise Conflict("Only an open wrong match or merged item can be put on Radarr/Sonarr", code="not_open")
    check.state = IGNORED
    check.facts = {**(check.facts or {}), "owner_verdict": MANAGER_WRONG, "owner_at": clock.now().isoformat()}
    await db.commit()
    log.info("plex match put on the manager", extra={"match_check_id": check.id, "outcome": check.outcome})
    return _summary(check, await _links(settings, adapters), _manager_web(settings), settings)


@router.get("/plex/summary", response_model=PlexSummary)
async def summary(db: Db, settings: Settings, adapters: AdaptersDep) -> PlexSummary:
    """The dashboard's count of open Plex problems (FR-015) and the status page's last check."""
    open_now = [CURRENT, MatchCheck.state == OPEN]
    problems = or_(MatchCheck.outcome.in_(mc.PROBLEMS), MatchCheck.request_mismatch.is_(True))
    return PlexSummary(
        enabled=settings.match_check.enabled,
        plex_configured=adapters.plex is not None,
        correction_mode=settings.match_check.correction_mode,
        open_problems=int(await db.scalar(select(func.count()).where(*open_now, problems)) or 0),
        waiting=int(
            await db.scalar(
                select(func.count()).where(*open_now, MatchCheck.outcome.in_(mc.PENDING), ~problems)
            )
            or 0
        ),
        auto_fixed=int(
            await db.scalar(
                select(func.count()).where(
                    PlexCorrection.actor == TRIAGE,
                    PlexCorrection.state == APPLIED,
                    PlexCorrection.created_at >= clock.now() - timedelta(days=7),
                )
            )
            or 0
        ),
        last_check_at=await db.scalar(select(func.max(MatchCheck.checked_at, type_=UTCDateTime()))),
    )


class OutcomeCount(BaseModel):
    outcome: str  # a problem outcome, or "request_mismatch"
    count: int


class PlexDay(BaseModel):
    day: date
    plex: int = 0  # corrections applied in Plex (match, split, poster)
    radarr: int = 0  # titles replaced in Radarr
    auto: int = 0  # of those, made by Triage alone


class RecentCorrection(BaseModel):
    kind: Literal["plex", "radarr"]
    action: str  # match | split | poster | define | replace
    check_id: int
    actor: str
    state: str
    before_title: str
    before_year: int | None
    after_title: str | None
    after_year: int | None
    at: datetime


class PlexStats(BaseModel):
    """The dashboard's matching section: how the library stands, what was corrected (#41)."""

    checked: int  # the items checked, each counted once (its latest check)
    verifiable: int  # of those, the ones Plex holds and Triage could judge
    correct: int
    open_by_outcome: list[OutcomeCount]  # what is left to settle, the most first
    corrected: int  # corrections in force (Plex and Radarr), undone ones left out
    corrected_by_triage: int
    corrected_last_30_days: int
    days: list[PlexDay]  # the last 30 days, oldest first
    latest: list[RecentCorrection]


UNJUDGED = (*mc.PENDING, mc.CANNOT_VERIFY, mc.FOLDER_NOT_FOUND)


@router.get("/plex/stats", response_model=PlexStats)
async def stats(db: Db) -> PlexStats:
    outcomes = dict(
        (
            await db.execute(
                select(MatchCheck.outcome, func.count()).where(CURRENT).group_by(MatchCheck.outcome)
            )
        )
        .tuples()
        .all()
    )
    checked = sum(int(n) for n in outcomes.values())
    unjudged = sum(int(outcomes.get(o, 0)) for o in UNJUDGED)
    open_now = [CURRENT, MatchCheck.state == OPEN]
    problems = dict(
        (
            await db.execute(
                select(MatchCheck.outcome, func.count())
                .where(*open_now, MatchCheck.outcome.in_(mc.PROBLEMS))
                .group_by(MatchCheck.outcome)
            )
        )
        .tuples()
        .all()
    )
    mismatched = await db.scalar(
        select(func.count()).where(
            *open_now, MatchCheck.request_mismatch.is_(True), MatchCheck.outcome.not_in(mc.PROBLEMS)
        )
    )
    open_by_outcome = [OutcomeCount(outcome=o, count=int(n)) for o, n in problems.items() if n]
    if mismatched:
        open_by_outcome.append(OutcomeCount(outcome="request_mismatch", count=int(mismatched)))
    open_by_outcome.sort(key=lambda o: -o.count)

    plex_rows = list(await db.scalars(select(PlexCorrection).order_by(PlexCorrection.id.desc())))
    radarr_rows = list(await db.scalars(select(RadarrReplacement).order_by(RadarrReplacement.id.desc())))
    in_force = [c.actor for c in plex_rows if c.state == APPLIED] + [
        r.actor for r in radarr_rows if r.state == APPLIED
    ]
    now = clock.now()
    today = now.date()
    per_day = {day: PlexDay(day=day) for day in (today - timedelta(days=n) for n in range(29, -1, -1))}
    applied: list[tuple[str, datetime, str]] = [
        *(("plex", c.created_at, c.actor) for c in plex_rows if c.state in (APPLIED, UNDONE)),
        *(("radarr", r.created_at, r.actor) for r in radarr_rows if r.state in (APPLIED, UNDONE)),
    ]  # what was applied, even if undone since; failures are no corrections
    for where, at, actor in applied:
        bucket = per_day.get(at.date())
        if bucket is None:
            continue
        if where == "plex":
            bucket.plex += 1
        else:
            bucket.radarr += 1
        bucket.auto += int(actor == TRIAGE)
    latest = sorted(
        [
            *(
                RecentCorrection(
                    kind="plex",
                    action=c.action or "match",
                    check_id=c.match_check_id,
                    actor=c.actor,
                    state=c.state,
                    before_title=c.previous_title,
                    before_year=c.previous_year,
                    after_title=c.new_title,
                    after_year=c.new_year,
                    at=c.created_at,
                )
                for c in plex_rows[:8]
            ),
            *(
                RecentCorrection(
                    kind="radarr",
                    action="replace",
                    check_id=r.match_check_id,
                    actor=r.actor,
                    state=r.state,
                    before_title=r.old_title,
                    before_year=r.old_year,
                    after_title=r.new_title,
                    after_year=r.new_year,
                    at=r.created_at,
                )
                for r in radarr_rows[:8]
            ),
        ],
        key=lambda c: c.at,
        reverse=True,
    )[:8]
    return PlexStats(
        checked=checked,
        verifiable=checked - unjudged,
        correct=int(outcomes.get(mc.CORRECT, 0)),
        open_by_outcome=open_by_outcome,
        corrected=len(in_force),
        corrected_by_triage=in_force.count(TRIAGE),
        corrected_last_30_days=sum(d.plex + d.radarr for d in per_day.values()),
        days=list(per_day.values()),
        latest=latest,
    )


# ---------------------------------------------------------------------- corrections (US2, US4)
class CandidateOut(BaseModel):
    guid: str
    title: str
    year: int | None
    score: int | None


class FixBody(BaseModel):
    # the title the owner chose when Plex found several; none: the single one found
    candidate_guid: str | None = Field(None, max_length=300)


class CorrectionRow(CorrectionOut):
    """A correction in the history: what it changed, on which movie or series."""

    check_id: int
    kind: str
    manager_id: int
    title: str
    year: int | None
    rating_key: str
    plex_web_url: str | None


class FixedCount(BaseModel):
    queued: int


class CorrectionsPage(BaseModel):
    items: list[CorrectionRow]
    next_cursor: int | None


def _corrections_allowed(settings: Settings) -> None:
    if settings.match_check.correction_mode == "report":
        raise Forbidden("Corrections are off: the correction mode is Observation", code="report_mode")


def _fixable_or_conflict(check: MatchCheck) -> None:
    if not fixable(check):
        raise Conflict("This check cannot be corrected from Triage", code="not_fixable")


@router.get("/plex/checks/{check_id}/candidates", response_model=list[CandidateOut])
async def check_candidates(check_id: int, db: Db, adapters: AdaptersDep) -> list[CandidateOut]:
    """The titles Plex's Fix Match finds for the expected ids: the owner picks one when several."""
    check = await _check(db, check_id)
    _fixable_or_conflict(check)
    if adapters.plex is None:
        raise ServiceUnavailable("Connect Plex first", code="plex_not_configured")
    try:
        found = await candidates(adapters.plex, check)
    except ServiceError as exc:
        raise ServiceUnavailable(f"Plex: {exc.message}", code="plex_unavailable") from exc
    return [CandidateOut(guid=c.guid, title=c.title, year=c.year, score=c.score) for c in found]


@router.post("/plex/checks/{check_id}/fix", status_code=202, response_model=Queued)
async def fix(check_id: int, body: FixBody, db: Db, settings: Settings, state: State) -> Queued:
    """Correct the match in Plex (FR-017): queued, applied by the worker, checked, undoable."""
    _corrections_allowed(settings)
    check = await _check(db, check_id)
    _fixable_or_conflict(check)
    item = await enqueue_fix(db, check, OWNER, body.candidate_guid)
    await db.commit()
    state.worker.wake()
    log.info("plex match correction asked", extra={"match_check_id": check.id, "queued": item is not None})
    return Queued(queued=item is not None)


class DefineBody(BaseModel):
    tmdb_id: int = Field(ge=1, le=99_999_999)  # the title the file really is, found on TMDB


@router.post("/plex/checks/{check_id}/define", status_code=202, response_model=Queued)
async def define(
    check_id: int, body: DefineBody, db: Db, settings: Settings, adapters: AdaptersDep, state: State
) -> Queued:
    """Both Plex and Radarr hold a wrong title (#46): Plex takes the one the owner found on TMDB
    (queued, checked, undoable like any correction); Radarr is left to fix there, marked so."""
    _corrections_allowed(settings)
    check = await _check(db, check_id)
    _fixable_or_conflict(check)
    if check.kind != mc.MOVIE:
        raise Conflict("Only a movie's title can be defined", code="not_definable")
    if body.tmdb_id == (check.manager_ids or {}).get("tmdb"):
        raise Conflict("That is Radarr's own title: correct Plex instead", code="same_title")
    try:
        details = await tmdb_details(db, adapters, body.tmdb_id, settings.tmdb.language)
    except ServiceError as exc:
        raise ServiceUnavailable(f"{exc.service}: {exc.message}") from exc
    defined = {
        "tmdb": body.tmdb_id,
        "imdb": details.imdb_id if details else None,
        "title": (details.title if details else None),
        "year": details.year if details else None,
    }
    item = await enqueue_fix(db, check, OWNER, defined=defined)
    if adapters.radarr is not None:
        await enqueue_replace(db, check, body.tmdb_id)  # and Radarr takes it too (#49)
    await db.commit()
    state.worker.wake()
    log.info("plex title defined", extra={"match_check_id": check.id, "queued": item is not None})
    return Queued(queued=item is not None)


@router.post("/plex/checks/{check_id}/split", status_code=202, response_model=Queued)
async def split(check_id: int, db: Db, settings: Settings, state: State) -> Queued:
    """Split in Plex an item that merged two titles, each in its own Radarr/Sonarr folder (#43):
    queued, applied by the worker, checked, undoable by merging back. Only on the owner's action."""
    _corrections_allowed(settings)
    check = await _check(db, check_id)
    if not splittable(check):
        raise Conflict("Only two titles Plex merged can be split", code="not_splittable")
    item = await enqueue_split(db, check)
    await db.commit()
    state.worker.wake()
    log.info("plex split asked", extra={"match_check_id": check.id, "queued": item is not None})
    return Queued(queued=item is not None)


class ReplaceBody(BaseModel):
    # the right title; none: the one Plex shows
    tmdb_id: int | None = Field(None, ge=1, le=99_999_999)


@router.post("/plex/checks/{check_id}/replace-in-radarr", status_code=202, response_model=Queued)
async def replace_in_radarr(
    check_id: int, body: ReplaceBody, db: Db, settings: Settings, adapters: AdaptersDep, state: State
) -> Queued:
    """Radarr holds the wrong title (#49): replace it by the right one on the same folder, files
    kept (queued, checked, put back on failure, undoable). Only on the owner's action."""
    _corrections_allowed(settings)
    check = await _check(db, check_id)
    if check.kind != mc.MOVIE or adapters.radarr is None:
        raise Conflict("Only a Radarr movie can be replaced", code="not_replaceable")
    if check.superseded_by is not None or check.outcome not in mc.JUDGED:
        raise Conflict("Only a current wrong match can be replaced", code="not_replaceable")
    items = [i for i in check.plex_items if isinstance(i, dict)]
    shown = (items[0].get("ids") or {}).get("tmdb") if len(items) == 1 else None
    tmdb_id = body.tmdb_id or (shown if isinstance(shown, int) else None)
    if tmdb_id is None:
        raise Conflict("No title to put in Radarr", code="no_title")
    if tmdb_id == (check.manager_ids or {}).get("tmdb"):
        raise Conflict("Radarr already holds that title", code="same_title")
    item = await enqueue_replace(db, check, tmdb_id)
    await db.commit()
    state.worker.wake()
    log.info("radarr replacement asked", extra={"match_check_id": check.id, "queued": item is not None})
    return Queued(queued=item is not None)


@router.post("/radarr/replacements/{replacement_id}/undo", status_code=202, response_model=Queued)
async def undo_replacement(replacement_id: int, db: Db, state: State) -> Queued:
    """The previous title back in Radarr, on the same folder, files kept (#49)."""
    replacement = await db.get(RadarrReplacement, replacement_id)
    if replacement is None:
        raise NotFound("Unknown replacement")
    if replacement.state != APPLIED:
        raise Conflict("Only an applied replacement can be undone", code="not_applied")
    item = await enqueue_replace_undo(db, replacement, OWNER)
    await db.commit()
    state.worker.wake()
    return Queued(queued=item is not None)


@router.post("/plex/corrections/{correction_id}/undo", status_code=202, response_model=Queued)
async def undo(correction_id: int, db: Db, state: State) -> Queued:
    """Put the previous match back (FR-021). Undoing an automatic correction keeps the item away
    from automatic corrections for good (FR-022). Allowed in every mode: undoing is always safe."""
    correction = await db.get(PlexCorrection, correction_id)
    if correction is None:
        raise NotFound("Unknown correction")
    if correction.state != APPLIED:
        raise Conflict("Only an applied correction can be undone", code="not_applied")
    if correction.actor == TRIAGE:
        check = await db.get(MatchCheck, correction.match_check_id)
        assert check is not None
        await block_auto_fix(db, check)
    item = await enqueue_undo(db, correction, OWNER)
    await db.commit()
    state.worker.wake()
    log.info("plex match undo asked", extra={"correction_id": correction.id, "queued": item is not None})
    return Queued(queued=item is not None)


@router.get("/plex/corrections", response_model=CorrectionsPage)
async def list_corrections(
    db: Db,
    settings: Settings,
    adapters: AdaptersDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    cursor: int | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> CorrectionsPage:
    """Every correction made in Plex, newest first, for the history."""
    query = (
        select(PlexCorrection, MatchCheck)
        .join(MatchCheck, MatchCheck.id == PlexCorrection.match_check_id)
        .order_by(PlexCorrection.id.desc())
    )
    if cursor:
        query = query.where(PlexCorrection.id < cursor)
    if q and q.strip():
        query = query.where(MatchCheck.manager_title.ilike(f"%{q.strip()}%"))
    rows = (await db.execute(query.limit(limit + 1))).tuples().all()
    link = await _links(settings, adapters)
    page = rows[:limit]
    return CorrectionsPage(
        items=[
            CorrectionRow(
                **CorrectionOut.model_validate(c, from_attributes=True).model_dump(),
                check_id=m.id,
                kind=m.kind,
                manager_id=m.manager_id,
                title=m.manager_title,
                year=m.manager_year,
                rating_key=c.rating_key,
                plex_web_url=link(c.rating_key) if link else None,
            )
            for c, m in page
        ],
        next_cursor=page[-1][0].id if len(rows) > limit and page else None,
    )


# ---------------------------------------------------------------------- scans (US3)
class ScanBody(BaseModel):
    manager: Literal["radarr", "sonarr"]
    root_folder_path: str = Field(min_length=1, max_length=500)


class MatchScanOut(BaseModel):
    id: int
    manager: str
    root_folder_path: str
    state: str  # running | done | cancelled
    total: int
    done: int
    counts: dict[str, int]  # current checks of the scan, per outcome
    fixable: int  # wrong or unmatched items "Fix all certain" may correct
    started_at: datetime
    finished_at: datetime | None


async def _scan_out(db: Db, scan: MatchScan) -> MatchScanOut:
    checks = await db.scalars(
        select(MatchCheck).where(MatchCheck.scan_id == scan.id, CURRENT, MatchCheck.state == OPEN)
    )
    return MatchScanOut(
        id=scan.id,
        manager=scan.manager,
        root_folder_path=scan.root_folder_path,
        state=scan.state,
        total=scan.total,
        done=scan.done,
        counts=await match_scan.counts(db, scan.id),
        fixable=sum(1 for c in checks if fixable(c)),
        started_at=scan.started_at,
        finished_at=scan.finished_at,
    )


async def _scan(db: Db, scan_id: int) -> MatchScan:
    scan = await db.get(MatchScan, scan_id)
    if scan is None:
        raise NotFound("Unknown scan")
    return scan


@router.post("/plex/scans", status_code=201, response_model=MatchScanOut)
async def start_match_scan(body: ScanBody, db: Db, adapters: AdaptersDep, state: State) -> MatchScanOut:
    """Check every movie or series of a root folder against Plex. Changes nothing in Plex."""
    manager = adapters.radarr if body.manager == "radarr" else adapters.sonarr
    if adapters.plex is None:
        raise ServiceUnavailable("Connect Plex first", code="plex_not_configured")
    if manager is None:
        raise ServiceUnavailable(
            f"Connect {body.manager.title()} first", code=f"{body.manager}_not_configured"
        )
    try:
        roots = [normalize(r.path) for r in await manager.root_folders()]
    except ServiceError as exc:
        raise ServiceUnavailable(exc.message, code=f"{body.manager}_unavailable") from exc
    path = normalize(body.root_folder_path)
    if path not in roots:
        raise Conflict("Not a root folder of this app", code="unknown_root_folder")
    if await db.scalar(select(MatchScan.id).where(MatchScan.state == match_scan.RUNNING).limit(1)):
        raise Conflict("A check of Plex is already running", code="scan_running")
    scan = MatchScan(
        manager=body.manager,
        root_folder_path=path,
        state=match_scan.RUNNING,
        total=0,
        done=0,
        counts={},
        started_at=clock.now(),
        finished_at=None,
    )
    db.add(scan)
    await db.flush()
    await queue.enqueue(db, match_scan.START, {"scan_id": scan.id})
    out = await _scan_out(db, scan)
    await db.commit()
    state.worker.wake()
    log.info("plex match scan started", extra={"scan_id": scan.id, "manager": body.manager})
    return out


@router.get("/plex/scans", response_model=list[MatchScanOut])
async def list_match_scans(db: Db) -> list[MatchScanOut]:
    scans = await db.scalars(select(MatchScan).order_by(MatchScan.id.desc()).limit(20))
    return [await _scan_out(db, s) for s in scans]


@router.get("/plex/scans/{scan_id}", response_model=MatchScanOut)
async def get_match_scan(scan_id: int, db: Db) -> MatchScanOut:
    return await _scan_out(db, await _scan(db, scan_id))


@router.post("/plex/scans/{scan_id}/cancel", response_model=MatchScanOut)
async def cancel_match_scan(scan_id: int, db: Db) -> MatchScanOut:
    scan = await _scan(db, scan_id)
    if scan.state != match_scan.RUNNING:
        raise Conflict("This check is not running", code="not_running")
    await match_scan.cancel(db, scan)
    out = await _scan_out(db, scan)
    await db.commit()
    return out


@router.post("/plex/scans/{scan_id}/fix-certain", status_code=202, response_model=FixedCount)
async def fix_certain(scan_id: int, db: Db, settings: Settings, state: State) -> FixedCount:
    """Correct every wrong or unmatched item of the scan whose right title Plex finds alone."""
    _corrections_allowed(settings)
    scan = await _scan(db, scan_id)
    checks = await db.scalars(
        select(MatchCheck).where(MatchCheck.scan_id == scan.id, CURRENT, MatchCheck.state == OPEN)
    )
    queued = 0
    for check in checks:
        if fixable(check) and await enqueue_fix(db, check, OWNER, certain_only=True):
            queued += 1
    await db.commit()
    state.worker.wake()
    log.info("plex match scan fixes asked", extra={"scan_id": scan.id, "queued": queued})
    return FixedCount(queued=queued)


@router.delete("/plex/scans/{scan_id}", status_code=204)
async def delete_match_scan(scan_id: int, db: Db) -> None:
    """Removes a finished scan; its open problems leave the list, corrections stay in the history."""
    scan = await _scan(db, scan_id)
    if scan.state == match_scan.RUNNING:
        raise Conflict("Stop the check first", code="running")
    for check in await db.scalars(select(MatchCheck).where(MatchCheck.scan_id == scan.id)):
        if check.state == OPEN:
            check.state = CLOSED
            check.facts = {**check.facts, "closed_reason": "scan_deleted"}
        check.scan_id = None
    await db.flush()
    await db.delete(scan)
    await db.commit()


# ---------------------------------------------------------------------- naming tip (US6)
class NamingTipOut(BaseModel):
    key: str
    service: str
    detail: str
    hint: str


@router.get("/plex/tips", response_model=list[NamingTipOut])
async def plex_tips(adapters: AdaptersDep) -> list[NamingTipOut]:
    """Radarr or Sonarr folder names without the id Plex matches on, and what to add."""
    return [NamingTipOut(**tip) for tip in await naming_tips(adapters)]
