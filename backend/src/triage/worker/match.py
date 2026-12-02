"""The ``match_check`` job (US1, research R7): after an import, wait for Plex to pick the files
up, compare, and keep one current check per movie or series.

Read-only towards every service: nothing here writes to Plex, Radarr, Sonarr or the request portal
(the corrections live in ``match_fix``; in automatic mode a certain problem queues one). While Plex
or a manager is unreachable the check waits instead of reporting a problem (FR-027).
"""

import logging
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from triage.adapters.types import Adapters, ExternalIds, Plex, PlexItem, SeerrMedia, ServiceError, Tmdb
from triage.core import clock, imagehash
from triage.core.activity import note, step
from triage.core.settings import AppSettings
from triage.domain import match_check as mc
from triage.domain import match_prompt
from triage.domain.paths import Mapping, normalize, translate
from triage.models import MatchCheck, Setting, WorkItem
from triage.worker import queue
from triage.worker.plex_index import MAX_AGE, load_index
from triage.worker.runner import JobContext
from triage.worker.seerr_links import lookup, request_index, seerr_index

log = logging.getLogger(__name__)

KIND = "match_check"
FIRST_DELAY = timedelta(seconds=60)  # Plex's watcher needs a moment; a burst of files becomes one check
BURST = timedelta(minutes=10)  # one check per movie or series per import burst (FR-013)
WAIT_STEPS_MIN = (2, 5, 10, 20, 40)  # then doubling, until the waiting window ends (FR-011)
UNMATCHED_LOOKS = 2  # Plex matches an item just after adding it: an unmatched new item is looked at again
DAILY = timedelta(days=1)  # "not in Plex yet" items are looked at again once a day
STALE_MISS = timedelta(minutes=1)  # a cached index older than this is read again when it misses the item
OUTAGE_MAX = timedelta(hours=1)

OPEN, FIXED, CLOSED, IGNORED = "open", "fixed", "closed", "ignored"
TRIGGERS = ("import", "scan", "recheck", "after_fix", "seerr")
CURSOR_KEY = "match_imports"  # when the import history of each manager was last read


# ---------------------------------------------------------------------------------- queueing
async def enqueue_check(
    db: AsyncSession, settings: AppSettings, kind: str, manager_id: int, trigger: str = "import"
) -> WorkItem | None:
    """Queue a check of one movie or series. An import already queued, or seen within the burst
    window, is not queued twice; a re-check brings a queued one forward. Returns the new item."""
    now = clock.now()
    rows = await db.scalars(
        select(WorkItem).where(
            WorkItem.kind == KIND,
            or_(WorkItem.state.in_([queue.PENDING, queue.RUNNING]), WorkItem.created_at >= now - BURST),
        )
    )
    same = [i for i in rows if i.ref.get("kind") == kind and i.ref.get("manager_id") == manager_id]
    if trigger in ("recheck", "after_fix"):
        waiting = [i for i in same if i.state == queue.PENDING]
        for item in waiting:
            item.next_attempt_at = min(item.next_attempt_at, now)
        if waiting or any(i.state == queue.RUNNING for i in same):
            await db.flush()
            return None
    elif same:
        return None
    window = timedelta(minutes=settings.match_check.wait_window_min)
    ref: dict[str, Any] = {
        "kind": kind,
        "manager_id": manager_id,
        "trigger": trigger,
        "attempt": 0,
        "attempt_until": (now + window).isoformat() if trigger == "import" else None,
    }
    delay = FIRST_DELAY if trigger == "import" else timedelta(0)
    return await queue.enqueue(db, KIND, ref, delay_s=delay.total_seconds())


async def _follow_up(db: AsyncSession, ref: dict[str, Any], delay: timedelta, **changes: Any) -> None:
    await queue.enqueue(db, KIND, {**ref, **changes}, delay_s=max(delay.total_seconds(), 0))


def wait_delay(attempt: int) -> timedelta:
    """2, 5, 10, 20, 40 min, then doubling: the pause after the ``attempt``-th look (from 0)."""
    if attempt < len(WAIT_STEPS_MIN):
        return timedelta(minutes=WAIT_STEPS_MIN[attempt])
    return timedelta(minutes=WAIT_STEPS_MIN[-1] * 2 ** (attempt - len(WAIT_STEPS_MIN) + 1))


def _time(value: object) -> datetime | None:
    return datetime.fromisoformat(value) if isinstance(value, str) and value else None


# ---------------------------------------------------------------------------------- persistence
async def current_check(db: AsyncSession, kind: str, manager_id: int) -> MatchCheck | None:
    """The latest check of a movie or series that no newer check replaced."""
    check: MatchCheck | None = await db.scalar(
        select(MatchCheck)
        .where(
            MatchCheck.kind == kind, MatchCheck.manager_id == manager_id, MatchCheck.superseded_by.is_(None)
        )
        .order_by(MatchCheck.id.desc())
        .limit(1)
    )
    return check


def _guids(items: list[Any]) -> list[str]:
    return sorted(str(i.get("guid")) for i in items if isinstance(i, dict))


async def record(
    db: AsyncSession,
    target: mc.ManagerItem,
    outcome_kind: str,
    outcome: mc.Outcome,
    trigger: str,
    check_id: int | None = None,
    scan_id: int | None = None,
) -> MatchCheck:
    """Store an outcome as the item's current check. The waiting check of this same run is
    completed in place; otherwise a new check supersedes the previous one, which closes if open,
    and inherits its ``auto_fix_blocked`` (and its dismissal, when nothing changed)."""
    current = await current_check(db, target.kind, target.id)
    # nothing to settle: a correct match, files Plex has not picked up yet (looked at daily), no id
    # to compare but the same title and year, or a merge nothing in Triage can act on (a leftover
    # copy outside Radarr/Sonarr, or another folder that joined this right title: its own check
    # carries the decision)
    likely = outcome_kind == mc.CANNOT_VERIFY and outcome.facts.get("reason") == mc.TITLES_AGREE
    settled = outcome_kind in (mc.CORRECT, mc.NOT_IN_PLEX) or likely or _idle_merge(outcome_kind, outcome)
    state = CLOSED if settled and not outcome.request_mismatch else OPEN
    values: dict[str, Any] = {
        "manager_title": target.title[:300],
        "manager_year": target.year,
        "manager_ids": target.ids.as_dict(),
        "manager_folder": target.folder[:500],
        "request": outcome.facts.get("request"),
        "plex_items": outcome.facts.get("plex_items", []),
        "outcome": outcome_kind,
        "request_mismatch": outcome.request_mismatch,
        "facts": outcome.facts,
        "checked_at": clock.now(),
    }
    if (
        current is not None
        and check_id is not None
        and current.id == check_id
        and current.outcome == mc.WAITING
    ):
        for key, value in values.items():
            setattr(current, key, value)
        current.state = state
        await db.flush()
        _logged(current)
        return current
    check = MatchCheck(
        kind=target.kind,
        manager_id=target.id,
        trigger=trigger if trigger in TRIGGERS else "recheck",
        scan_id=scan_id,
        state=state,
        auto_fix_blocked=bool(current and current.auto_fix_blocked),
        **values,
    )
    if (
        current is not None
        and current.state == IGNORED
        and state == OPEN
        and current.outcome == outcome_kind
        and _guids(current.plex_items) == _guids(values["plex_items"])
    ):
        check.state = IGNORED  # dismissed by the owner, and nothing changed since
        for kept in ("owner_verdict", "defined"):  # "Radarr/Sonarr is wrong", the title defined (#46)
            if (current.facts or {}).get(kept):
                check.facts = {**check.facts, kept: current.facts[kept]}
    elif (
        current is not None and current.state == IGNORED and state == OPEN and _holds_defined(current, values)
    ):
        # the owner defined the right title, Plex holds it: only Radarr/Sonarr is left to fix (#46)
        check.state = IGNORED
        check.facts = {
            **check.facts,
            "owner_verdict": current.facts.get("owner_verdict"),
            "defined": current.facts["defined"],
        }
    db.add(check)
    await db.flush()
    if current is not None:
        current.superseded_by = check.id
        if current.state == OPEN:
            current.state = CLOSED
        await db.flush()
    _logged(check)
    return check


def _holds_defined(current: MatchCheck, values: dict[str, Any]) -> bool:
    defined = (current.facts or {}).get("defined")
    if not isinstance(defined, dict) or values["outcome"] != mc.WRONG_MATCH:
        return False
    for item in values["plex_items"]:
        ids = item.get("ids") if isinstance(item, dict) else None
        if isinstance(ids, dict) and any(
            defined.get(k) is not None and str(defined.get(k)).casefold() == str(ids.get(k)).casefold()
            for k in ("tmdb", "imdb")
        ):
            return True
    return False


def _idle_merge(outcome_kind: str, outcome: mc.Outcome) -> bool:
    merge = outcome.facts.get("merge")
    return (
        outcome_kind == mc.MERGED
        and isinstance(merge, dict)
        and merge.get("cause") in (mc.STRAY, mc.JOINED_BY)
    )


def _logged(check: MatchCheck) -> None:
    keys = [str(i.get("rating_key")) for i in check.plex_items if isinstance(i, dict)]
    log.info(
        "plex match checked",
        extra={
            "match_check_id": check.id,
            "kind": check.kind,
            "manager_id": check.manager_id,
            "outcome": check.outcome,
            "rating_key": keys[0] if len(keys) == 1 else keys or None,
        },
    )


async def _close_gone(db: AsyncSession, kind: str, manager_id: int) -> None:
    """The movie or series left Radarr/Sonarr: its open problem is closed as no longer present."""
    current = await current_check(db, kind, manager_id)
    if current is not None and current.state == OPEN:
        current.state = CLOSED
        current.facts = {**current.facts, "closed_reason": "gone"}
        current.checked_at = clock.now()
        await db.flush()


# ---------------------------------------------------------------------------------- the chain
async def manager_item(adapters: Adapters, kind: str, manager_id: int) -> mc.ManagerItem | None:
    if kind == mc.MOVIE:
        assert adapters.radarr is not None
        movie = await adapters.radarr.movie(manager_id)
        if movie is None:
            return None
        ids = ExternalIds(tmdb=movie.tmdb_id, imdb=movie.imdb_id)
        return mc.ManagerItem(
            mc.MOVIE,
            movie.id,
            movie.title,
            movie.year,
            ids,
            movie.path or "",
            runtime=movie.runtime,
            file_s=movie.file_runtime_s,
            poster_url=movie.poster_url,
            file_name=movie.file_name,
            other_titles=movie.other_titles,
            web_slug=str(movie.tmdb_id) if movie.tmdb_id else None,  # Radarr's address: /movie/<tmdb>
            overview=movie.overview,
        )
    assert adapters.sonarr is not None
    series = await adapters.sonarr.series(manager_id)
    if series is None:
        return None
    ids = ExternalIds(tmdb=series.tmdb_id, imdb=series.imdb_id, tvdb=series.tvdb_id)
    return mc.ManagerItem(
        mc.SERIES,
        series.id,
        series.title,
        series.year,
        ids,
        series.path or "",
        runtime=series.runtime,
        poster_url=series.poster_url,
        web_slug=series.title_slug,
        overview=series.overview,
    )


async def find_request(
    adapters: Adapters, settings: AppSettings, target: mc.ManagerItem, *, max_age: timedelta | None = None
) -> mc.RequestRef | None:
    """The portal's request for a movie: the one sent to this Radarr movie, else the one for its
    TMDB id. Series are not looked up (the portal adapter reads movie requests only). The portal
    being down never holds the check back: the request step is skipped. A check reads the requests
    now; a scan reads them once for all its items (``max_age``)."""
    if target.kind != mc.MOVIE:
        return None
    by_tmdb = await request_index(adapters.seerr, settings, max_age=max_age)
    if by_tmdb is None:
        return None
    found = next((r for r in by_tmdb.values() if r.radarr_id == target.id), None)
    if found is None and target.ids.tmdb is not None:
        found = by_tmdb.get(target.ids.tmdb)
    if found is None:
        return None
    title = None
    if target.ids.tmdb is not None and found.tmdb_id != target.ids.tmdb and adapters.tmdb is not None:
        try:
            title = (await adapters.tmdb.details(found.tmdb_id)).title
        except ServiceError:
            title = None
    return mc.RequestRef(found.tmdb_id, found.requested_by, title, found.requested_at)


async def tmdb_gone(tmdb: Tmdb, tmdb_id: int) -> bool:
    """TMDB answers that it does not know this id (deleted or merged); down, it tells nothing."""
    try:
        await tmdb.details(tmdb_id)
    except ServiceError as exc:
        return exc.missing
    return False


async def tmdb_facts(tmdb: Tmdb, target: mc.ManagerItem, plex: PlexItem) -> mc.TmdbFacts:
    """TMDB's word on both titles of a disputed movie: the runtime of Plex's, and whether either
    id has vanished. TMDB down: what it could not tell stays unknown."""
    runtime, plex_gone, overview = None, False, None
    if plex.ids.tmdb:
        try:
            details = await tmdb.details(plex.ids.tmdb)
            runtime, overview = details.runtime, details.overview
        except ServiceError as exc:
            plex_gone = exc.missing
    manager_gone = bool(target.ids.tmdb) and await tmdb_gone(tmdb, target.ids.tmdb or 0)
    return mc.TmdbFacts(
        plex_runtime=runtime, manager_gone=manager_gone, plex_gone=plex_gone, plex_overview=overview
    )


OWNERS_AGE = timedelta(minutes=10)  # one read of Radarr's/Sonarr's folders serves a burst or a scan
_owners: dict[tuple[str, str], tuple[datetime, dict[str, mc.Owner]]] = {}


def clear_owners() -> None:
    _owners.clear()


async def owners(adapters: Adapters, settings: AppSettings, kind: str) -> dict[str, mc.Owner] | None:
    """Every Radarr movie's (Sonarr series') folder as Plex sees it, and whose it is: what tells a
    merged item's other folder apart (#43). None while the manager does not answer."""
    manager_url = settings.radarr.url if kind == mc.MOVIE else settings.sonarr.url
    now = clock.now()
    cached = _owners.get((kind, manager_url))
    if cached is not None and now - cached[0] < OWNERS_AGE:
        return cached[1]
    mappings = [Mapping(m.plex_prefix, m.manager_prefix) for m in settings.path_mappings]
    found: dict[str, mc.Owner] = {}
    try:
        if kind == mc.MOVIE and adapters.radarr is not None:
            for m in await adapters.radarr.movies():
                if m.path:
                    found[normalize(translate(m.path, mappings, to="plex")[0])] = mc.Owner(
                        m.id, m.title, m.year
                    )
        elif kind == mc.SERIES and adapters.sonarr is not None:
            for s in await adapters.sonarr.series_list():
                if s.path:
                    found[normalize(translate(s.path, mappings, to="plex")[0])] = mc.Owner(
                        s.id, s.title, s.year
                    )
        else:
            return None
    except ServiceError as exc:
        log.warning("Radarr/Sonarr folders unavailable", extra={"error": exc.message})
        return None
    _owners[(kind, manager_url)] = (now, found)
    return found


async def settle(
    adapters: Adapters, settings: AppSettings, chain: mc.Chain, previous: MatchCheck | None
) -> mc.Outcome:
    """Compare, then for what needs it: a merged item learns whose its other folders are, a
    disputed one is weighed with TMDB and the AI (#42, #43)."""
    outcome = mc.compare(chain)
    if outcome.kind == mc.MERGED:
        found = await owners(adapters, settings, chain.item.kind)
        if found is not None:
            chain = replace(chain, owners=found)
            outcome = mc.compare(chain)
    return await judged(adapters, chain, outcome, settings, previous)


async def judged(
    adapters: Adapters,
    chain: mc.Chain,
    outcome: mc.Outcome,
    settings: AppSettings | None = None,
    previous: MatchCheck | None = None,
) -> mc.Outcome:
    """A disputed item is judged again with TMDB's word on both titles (movies), so that the stored
    verdict (the list's) is the one the check's page shows, and with the AI's opinion when the AI is
    set up (#43). The AI's answer is kept with the check, and reused while the facts stay the same."""
    if outcome.facts.get("judge") is None or len(chain.plex_items) != 1:
        return outcome
    plex = chain.plex_items[0]
    tmdb = None
    if chain.item.kind == mc.MOVIE and adapters.tmdb is not None:
        tmdb = await tmdb_facts(adapters.tmdb, chain.item, plex)
    opinion = await ai_opinion(adapters, settings, chain, plex, tmdb, previous)
    pick = opinion.get("pick") if opinion and opinion.get("pick") in match_prompt.CHOICES else None
    art = await artwork(adapters, chain.item, plex, previous) if outcome.kind == mc.WRONG_MATCH else None
    if tmdb is None and pick is None:
        result = outcome if opinion is None else _with_ai(outcome, opinion)
    else:
        again = mc.compare(replace(chain, tmdb=tmdb, ai_pick=pick))
        result = again if opinion is None else _with_ai(again, opinion)
    if art is not None:
        result = mc.Outcome(result.kind, result.request_mismatch, {**result.facts, "artwork": art})
    return result


async def artwork(
    adapters: Adapters, target: mc.ManagerItem, plex: PlexItem, previous: MatchCheck | None
) -> dict[str, Any] | None:
    """Whose poster Plex shows (#48): its own title's, or the other one's — typically the poster
    file Radarr wrote in the folder for the title it holds. Compared by image fingerprint with both
    titles' TMDB posters; kept while Plex's poster and both titles stay the same."""
    if adapters.tmdb is None or adapters.plex is None or not plex.thumb or target.kind != mc.MOVIE:
        return None
    key = f"{plex.thumb}|{target.ids.tmdb}|{plex.ids.tmdb}"
    known = (previous.facts or {}).get("artwork") if previous is not None else None
    if isinstance(known, dict) and known.get("key") == key:
        return known
    try:
        shown = await adapters.plex.poster(plex.rating_key)
        ours = await _tmdb_poster(adapters.tmdb, target.ids.tmdb)
        theirs = await _tmdb_poster(adapters.tmdb, plex.ids.tmdb)
    except ServiceError:
        return None  # tried again on the next check
    seen = await imagehash.dhash(shown[0]) if shown else None
    if seen is None:
        return None
    to_manager = imagehash.distance(seen, ours) if ours is not None else None
    to_plex = imagehash.distance(seen, theirs) if theirs is not None else None
    side = imagehash.closer(to_manager, to_plex)
    return {
        "key": key,
        "shows": {"a": "manager", "b": "plex"}.get(side or ""),
        "manager": to_manager,
        "plex": to_plex,
    }


async def _tmdb_poster(tmdb: Tmdb, tmdb_id: int | None) -> int | None:
    if not tmdb_id:
        return None
    try:
        details = await tmdb.details(tmdb_id)
    except ServiceError as exc:
        if exc.missing:
            return None
        raise
    image = await tmdb.image(details.poster_url) if details.poster_url else None
    return await imagehash.dhash(image) if image else None


def _with_ai(outcome: mc.Outcome, opinion: dict[str, Any]) -> mc.Outcome:
    return mc.Outcome(outcome.kind, outcome.request_mismatch, {**outcome.facts, "ai": opinion})


async def ai_opinion(
    adapters: Adapters,
    settings: AppSettings | None,
    chain: mc.Chain,
    plex: PlexItem,
    tmdb: mc.TmdbFacts | None,
    previous: MatchCheck | None,
) -> dict[str, Any] | None:
    """The AI's word on which title the file is: the previous check's when nothing changed, else
    asked now. None without an AI (or when the owner never asks it); an error is kept, never raised:
    the check never waits for the AI."""
    if (
        settings is None
        or adapters.ollama is None
        or not settings.ai_enabled
        or settings.ollama.ask == "never"
    ):
        return None
    item = chain.item
    movie = item.kind == mc.MOVIE
    file_s = item.file_s or (round(plex.duration_ms / 1000) if plex.duration_ms and movie else None)
    facts = match_prompt.MatchFacts(
        kind=item.kind,
        file_name=item.file_name or (plex.files[0] if plex.files else None),
        file_minutes=round(file_s / 60) if file_s and movie else None,
        folder=item.folder,
        manager_title=item.title,
        manager_year=item.year,
        manager_runtime=item.runtime,
        manager_overview=item.overview,
        manager_other_titles=item.other_titles,
        plex_title=plex.title,
        plex_year=plex.year,
        plex_runtime=tmdb.plex_runtime if tmdb else None,
        plex_overview=(tmdb.plex_overview if tmdb else None) or plex.summary,
    )
    key = facts.key()
    known = (previous.facts or {}).get("ai") if previous is not None else None
    if isinstance(known, dict) and known.get("key") == key and not known.get("error"):
        return known
    system, user = match_prompt.build_match_prompt(facts, settings.tmdb.language)
    try:
        with step("ai") as asking:
            verdict = await adapters.ollama.classify(system, user, match_prompt.CHOICES)
            asking.detail = verdict.category
    except ServiceError as exc:
        log.warning("AI unavailable for the match check", extra={"error": exc.message})
        return {
            "key": key,
            "error": exc.message,
            "model": settings.ollama.model,
            "at": clock.now().isoformat(),
        }
    return {
        "key": key,
        "pick": verdict.category,  # manager | plex | unsure
        "confidence": verdict.confidence,
        "reasoning": verdict.reasoning,
        "model": settings.ollama.model,
        "duration_ms": verdict.duration_ms,
        "at": clock.now().isoformat(),
    }


async def build(
    plex: Plex,
    settings: AppSettings,
    target: mc.ManagerItem,
    request: mc.RequestRef | None,
    *,
    fresh: bool,
    seerr: SeerrMedia | None = None,
) -> mc.Chain:
    plex_type = mc.PLEX_TYPE[target.kind]
    mappings = [Mapping(m.plex_prefix, m.manager_prefix) for m in settings.path_mappings]
    index, read_at = await load_index(plex, settings, plex_type, max_age=None if fresh else MAX_AGE)
    chain = mc.build_chain(target, request, index, mappings, seerr)
    if not chain.plex_items and not fresh and clock.now() - read_at >= STALE_MISS:
        index, _ = await load_index(plex, settings, plex_type, max_age=None)
        chain = mc.build_chain(target, request, index, mappings, seerr)
    return chain


# ---------------------------------------------------------------------------------- the job
async def match_check_job(ctx: JobContext, item: WorkItem) -> None:
    ref = dict(item.ref)
    kind, manager_id = str(ref["kind"]), int(ref["manager_id"])
    trigger = str(ref.get("trigger") or "import")
    settings, adapters = ctx.settings, ctx.adapters
    if not settings.match_check.enabled and (trigger in ("import", "seerr") or ref.get("daily")):
        return  # turned off: no new automatic check; the owner's re-checks still run
    manager = adapters.radarr if kind == mc.MOVIE else adapters.sonarr
    if adapters.plex is None or manager is None:
        return
    try:
        with step("manager"):
            target = await manager_item(adapters, kind, manager_id)
    except ServiceError as exc:
        await _outage(ctx.db, ref, exc, None)
        return
    if target is None:
        await _close_gone(ctx.db, kind, manager_id)
        return
    note(
        title=target.title,
        radarr_id=target.id if kind == mc.MOVIE else None,
        trigger="daily" if ref.get("daily") else trigger,
    )
    request = await find_request(adapters, settings, target)
    seerr = lookup(await seerr_index(adapters.seerr, settings), target)
    try:
        with step("plex") as plex_step:
            chain = await build(
                adapters.plex,
                settings,
                target,
                request,
                fresh=trigger in ("recheck", "after_fix") and not ref.get("daily"),
                seerr=seerr,
            )
            previous = await current_check(ctx.db, kind, manager_id)
            outcome = await settle(adapters, settings, chain, previous)
            plex_step.detail = outcome.kind
    except ServiceError as exc:
        await _outage(ctx.db, ref, exc, target)
        return

    now = clock.now()
    until = _time(ref.get("attempt_until"))
    attempt = int(ref.get("attempt") or 0)
    still_settling = outcome.kind == mc.UNMATCHED and attempt < UNMATCHED_LOOKS
    if until is not None and now < until and (outcome.kind == mc.NOT_IN_PLEX or still_settling):
        check = await record(ctx.db, target, mc.WAITING, outcome, trigger, ref.get("check_id"))
        next_at = min(now + wait_delay(attempt), until)
        await _follow_up(ctx.db, ref, next_at - now, check_id=check.id, attempt=attempt + 1, outages=0)
        note(outcome=mc.WAITING)
        return
    check = await record(ctx.db, target, outcome.kind, outcome, trigger, ref.get("check_id"))
    if outcome.kind == mc.NOT_IN_PLEX:
        await _daily(ctx.db, item, kind, manager_id)
    from triage.worker.match_fix import TRIAGE, auto_fix_allowed, enqueue_fix  # a cycle otherwise

    if trigger != "after_fix" and auto_fix_allowed(check, settings):
        await enqueue_fix(ctx.db, check, TRIAGE)  # automatic mode: corrected if the target is certain
    from triage.worker.match_poster import maybe_fix_poster

    await maybe_fix_poster(ctx.db, check, settings)  # another title's poster, in the "fix" mode
    note(outcome=check.outcome)


async def _daily(db: AsyncSession, item: WorkItem, kind: str, manager_id: int) -> None:
    """One look a day at an item Plex still does not have, until it appears or is closed."""
    queued = await db.scalars(select(WorkItem).where(WorkItem.kind == KIND, WorkItem.state == queue.PENDING))
    if any(
        i.id != item.id and i.ref.get("kind") == kind and i.ref.get("manager_id") == manager_id
        for i in queued
    ):
        return
    ref = {"kind": kind, "manager_id": manager_id, "trigger": "recheck", "daily": True, "attempt": 0}
    await _follow_up(db, ref, DAILY, attempt_until=None)


async def _outage(
    db: AsyncSession, ref: dict[str, Any], exc: ServiceError, target: mc.ManagerItem | None
) -> None:
    """A service did not answer: no outcome. A new import is shown as waiting; the check is tried
    again later, at growing intervals (FR-027)."""
    kind, manager_id = str(ref["kind"]), int(ref["manager_id"])
    outage = {"service": exc.service, "message": exc.message, "at": clock.now().isoformat()}
    current = await current_check(db, kind, manager_id)
    check_id = ref.get("check_id")
    if current is not None and current.id == check_id and current.outcome == mc.WAITING:
        current.facts = {**current.facts, "outage": outage}
        await db.flush()
    elif (ref.get("trigger") or "import") == "import":
        known = target or mc.ManagerItem(
            kind,
            manager_id,
            current.manager_title if current else f"#{manager_id}",
            current.manager_year if current else None,
            ExternalIds(**current.manager_ids) if current else ExternalIds(),
            current.manager_folder if current else "",
        )
        facts: dict[str, Any] = {
            "manager": known.as_dict(),
            "plex_items": [],
            "outage": outage,
            "request": None,
        }
        check = await record(db, known, mc.WAITING, mc.Outcome(mc.WAITING, False, facts), "import")
        check_id = check.id
    outages = int(ref.get("outages") or 0) + 1
    delay = min(queue.backoff(outages), OUTAGE_MAX)
    log.warning("plex match check waits for a service", extra={"service": exc.service, "error": exc.message})
    await _follow_up(db, ref, delay, check_id=check_id, outages=outages)


# ---------------------------------------------------------------------------------- import fallback
async def poll_imports(ctx: JobContext) -> None:
    """At each poll, the imports Radarr and Sonarr made since the previous poll get their check
    (the fallback when their webhooks are not set up). Off while the match check is off."""
    settings = ctx.settings
    if not settings.match_check.enabled or ctx.adapters.plex is None:
        return
    row = await ctx.db.get(Setting, CURSOR_KEY)
    cursor = dict(row.value) if row else {}
    now = clock.now()
    floor = now - timedelta(minutes=settings.match_check.wait_window_min)
    managers = (("radarr", ctx.adapters.radarr, mc.MOVIE), ("sonarr", ctx.adapters.sonarr, mc.SERIES))
    for name, manager, kind in managers:
        if manager is None:
            continue
        since = max(_time(cursor.get(name)) or floor, floor)
        try:
            events = await manager.history_since(since)
        except ServiceError as exc:
            log.warning("import history unavailable", extra={"service": exc.service, "error": exc.message})
            continue
        for manager_id in dict.fromkeys(e.item_id for e in events):
            await enqueue_check(ctx.db, settings, kind, manager_id, "import")
        cursor[name] = now.isoformat()
    if row is None:
        ctx.db.add(Setting(key=CURSOR_KEY, value=cursor))
    else:
        row.value = cursor
    await ctx.db.flush()
