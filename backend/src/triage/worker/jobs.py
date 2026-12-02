"""Wires the job handlers and hooks into one worker. Each user story adds its jobs here."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from triage.adapters.factory import AdapterFactory
from triage.worker.classify import classify_job
from triage.worker.email import notify_held, send_email_job
from triage.worker.match import match_check_job
from triage.worker.match_fix import match_fix_job, match_undo_job
from triage.worker.match_poster import match_poster_job
from triage.worker.match_replace import match_replace_job, match_replace_undo_job
from triage.worker.match_scan import match_scan_item_job, match_scan_start_job
from triage.worker.match_split import match_split_job
from triage.worker.move import move_given_up, move_job
from triage.worker.poller import poll
from triage.worker.requests import seerr_requests_job
from triage.worker.runner import Handler, Worker
from triage.worker.scan import scan_movie_job, scan_start_job
from triage.worker.titles import refresh_titles_job
from triage.worker.verify_request import verify_request_job

# Every kind of work item and its handler (the activity page names each one: work.<kind>).
HANDLERS: dict[str, Handler] = {
    "classify": classify_job,
    "move": move_job,
    "send_email": send_email_job,
    "scan_start": scan_start_job,
    "scan_movie": scan_movie_job,
    "verify_request": verify_request_job,
    "refresh_titles": refresh_titles_job,
    "seerr_requests": seerr_requests_job,
    "match_check": match_check_job,  # the Plex match check (feature 002)
    "match_fix": match_fix_job,
    "match_undo": match_undo_job,
    "match_split": match_split_job,
    "match_poster": match_poster_job,
    "match_replace": match_replace_job,
    "match_replace_undo": match_replace_undo_job,
    "match_scan_start": match_scan_start_job,
    "match_scan_item": match_scan_item_job,
}


def build_worker(
    session_factory: async_sessionmaker[AsyncSession], adapter_factory: AdapterFactory
) -> Worker:
    return Worker(
        session_factory,
        adapter_factory,
        dict(HANDLERS),
        poll=poll,
        after_drain=notify_held,
        give_up={"move": move_given_up},
    )
