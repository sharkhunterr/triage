"""The Plex match check API (contracts/http-api.md — Settings & connections, Plex tab)."""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select

from triage.api.deps import AdaptersDep, Db, Owner, Settings, State
from triage.api.settings import ServiceUnavailable
from triage.core.errors import Conflict, NotFound
from triage.core.settings import PathMapping
from triage.domain import match_check as mc
from triage.domain.paths import Mapping, normalize, translate
from triage.models import MatchCheck, PlexCorrection
from triage.models.base import UTCDateTime
from triage.worker.match import IGNORED, OPEN, enqueue_check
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
FIXABLE = (mc.WRONG_MATCH, mc.UNMATCHED)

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
# a correct match is counted, never listed — unless Radarr is not what was requested
LISTABLE = or_(MatchCheck.outcome != mc.CORRECT, MatchCheck.request_mismatch.is_(True))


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


class CorrectionOut(BaseModel):
    id: int
    actor: str
    state: str
    previous_title: str
    previous_year: int | None
    new_title: str | None
    new_year: int | None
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


class CheckDetail(CheckSummary):
    manager_folder: str
    plex_folder: str | None
    mapping: MappingOut | None
    request: RequestOut | None
    plex_items: list[PlexItemOut]
    facts: dict[str, Any]
    corrections: list[CorrectionOut]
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


def _summary(check: MatchCheck, link: Callable[[str], str] | None) -> CheckSummary:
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
    )


def _actions(check: MatchCheck, settings: Settings, web_url: str | None) -> list[str]:
    actions = ["recheck"]
    if check.state == OPEN:
        actions.append("ignore")
    if web_url:
        actions.append("open_in_plex")
    if settings.match_check.correction_mode != "report" and check.state == OPEN and check.outcome in FIXABLE:
        actions.append("fix")  # offered by the API; the corrections themselves arrive with user story 2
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
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=12, le=96)] = 24,
) -> ChecksPage:
    """The current check of each movie and series, problems first, a page at a time."""
    scope = [CURRENT] if kind is None else [CURRENT, MatchCheck.kind == kind]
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
        items=[_summary(c, link) for c in checks], total=total, page=page, size=size, counts_by_outcome=counts
    )


@router.get("/plex/checks/{check_id}", response_model=CheckDetail)
async def get_check(check_id: int, db: Db, settings: Settings, adapters: AdaptersDep) -> CheckDetail:
    """A check with its whole chain: request, Radarr/Sonarr item, Plex item(s), and the facts."""
    check = await _check(db, check_id)
    summary = _summary(check, await _links(settings, adapters))
    facts = check.facts or {}
    mapping = facts.get("mapping")
    request = check.request
    corrections = await db.scalars(
        select(PlexCorrection).where(PlexCorrection.match_check_id == check.id).order_by(PlexCorrection.id)
    )
    items = [i for i in check.plex_items if isinstance(i, dict) and i.get("rating_key") is not None]
    return CheckDetail(
        **summary.model_dump(),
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
        actions=_actions(check, settings, summary.plex_web_url),
        auto_fix_blocked=check.auto_fix_blocked,
        superseded_by=check.superseded_by,
    )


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
    return _summary(check, await _links(settings, adapters))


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
        last_check_at=await db.scalar(select(func.max(MatchCheck.checked_at, type_=UTCDateTime()))),
    )
