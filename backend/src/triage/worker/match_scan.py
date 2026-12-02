"""Owner-started checks of a whole Radarr or Sonarr root folder against Plex (US3, FR-023 to FR-025).

Proposals only: a scan reads Radarr/Sonarr and Plex and stores one check per item; it never writes
to Plex, whatever the correction mode — corrections follow only the owner's "Fix" or "Fix all
certain". One fresh read of the watched Plex libraries serves the whole scan (research R8).
"""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from triage.core import clock
from triage.core.activity import note, step
from triage.core.settings import same_folder
from triage.domain import match_check as mc
from triage.domain.paths import Mapping
from triage.models import MatchCheck, MatchScan, WorkItem
from triage.worker import queue
from triage.worker.match import current_check, find_request, judged, manager_item, record
from triage.worker.plex_index import load_index
from triage.worker.runner import JobContext
from triage.worker.seerr_links import INDEX_AGE, lookup, seerr_index

START, ITEM = "match_scan_start", "match_scan_item"
RUNNING, DONE, CANCELLED = "running", "done", "cancelled"
SCAN_INDEX_AGE = timedelta(hours=6)  # the index read at the start serves every item of the scan


async def match_scan_start_job(ctx: JobContext, item: WorkItem) -> None:
    scan = await ctx.db.get(MatchScan, item.ref["scan_id"])
    plex = ctx.adapters.plex
    if scan is None or scan.state != RUNNING or plex is None:
        return
    kind = mc.MOVIE if scan.manager == "radarr" else mc.SERIES
    with step("manager") as listing:
        if kind == mc.MOVIE:
            assert ctx.adapters.radarr is not None
            found = [(m.id, m.title) for m in await ctx.adapters.radarr.movies()
                     if same_folder(m.root_folder_path, scan.root_folder_path)]  # fmt: skip
        else:
            assert ctx.adapters.sonarr is not None
            found = [(s.id, s.title) for s in await ctx.adapters.sonarr.series_list()
                     if same_folder(s.root_folder_path, scan.root_folder_path)]  # fmt: skip
        listing.detail = str(len(found))
    with step("plex"):
        await load_index(plex, ctx.settings, mc.PLEX_TYPE[kind], max_age=None)
    scan.total = len(found)
    note(title=scan.root_folder_path)
    if not found:
        await finish(ctx.db, scan, DONE)
        return
    for manager_id, _ in sorted(found, key=lambda f: f[1].casefold()):
        await queue.enqueue(ctx.db, ITEM, {"scan_id": scan.id, "kind": kind, "manager_id": manager_id})


async def match_scan_item_job(ctx: JobContext, item: WorkItem) -> None:
    scan = await ctx.db.get(MatchScan, item.ref["scan_id"])
    plex = ctx.adapters.plex
    if scan is None or scan.state != RUNNING or plex is None:
        return
    kind, manager_id = str(item.ref["kind"]), int(item.ref["manager_id"])
    with step("manager"):
        target = await manager_item(ctx.adapters, kind, manager_id)
    if target is not None:
        note(title=target.title, radarr_id=target.id if kind == mc.MOVIE else None, trigger="scan")
        with step("plex") as comparing:
            # the index read at the start (Plex down: this item is tried again later)
            index, _ = await load_index(plex, ctx.settings, mc.PLEX_TYPE[kind], max_age=SCAN_INDEX_AGE)
            mappings = [Mapping(m.plex_prefix, m.manager_prefix) for m in ctx.settings.path_mappings]
            seerr = lookup(await seerr_index(ctx.adapters.seerr, ctx.settings), target)
            # the requests read once for the whole scan, like Seerr's links
            request = await find_request(ctx.adapters, ctx.settings, target, max_age=INDEX_AGE)
            chain = mc.build_chain(target, request, index, mappings, seerr)
            previous = await current_check(ctx.db, kind, manager_id)
            outcome = await judged(ctx.adapters, chain, mc.compare(chain), ctx.settings, previous)
            comparing.detail = outcome.kind
        check = await record(ctx.db, target, outcome.kind, outcome, "scan", scan_id=scan.id)
        note(outcome=check.outcome)
    scan.done += 1
    if scan.done >= scan.total:
        await finish(ctx.db, scan, DONE)


async def counts(db: AsyncSession, scan_id: int) -> dict[str, int]:
    """The outcomes of a scan's checks that are still current (a later check replaces them)."""
    rows = await db.execute(
        select(MatchCheck.outcome, func.count())
        .where(MatchCheck.scan_id == scan_id, MatchCheck.superseded_by.is_(None))
        .group_by(MatchCheck.outcome)
    )
    return {str(name): int(n) for name, n in rows.tuples().all()}


async def finish(db: AsyncSession, scan: MatchScan, state: str) -> None:
    scan.state = state
    scan.finished_at = clock.now()
    scan.counts = await counts(db, scan.id)
    await db.flush()


async def cancel(db: AsyncSession, scan: MatchScan) -> int:
    """Stops a running scan: the items not checked yet are dropped; the checks made stay."""
    dropped = await queue.cancel(db, (START, ITEM), scan_id=scan.id)
    await finish(db, scan, CANCELLED)
    return dropped
