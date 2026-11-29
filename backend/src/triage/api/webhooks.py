"""Webhooks (public, secret-protected; they only wake the worker or queue work).

- Seerr (Overseerr / Jellyseerr): an approved movie request triggers an immediate poll; the secret
  comes in the portal's "Authorization Header" field.
- Radarr and Sonarr (Connect → Webhook): an import queues one Plex match check per movie or
  series and burst (research R7); the secret comes in the URL (``?secret=``), the only place both
  apps let the owner put it.
"""

import hmac
import logging
from typing import Any, Literal

from fastapi import APIRouter, Body, Header, Query, Response
from pydantic import BaseModel

from triage.api.deps import Db, Settings, State
from triage.core.errors import Unauthorized
from triage.domain import match_check as mc
from triage.worker.match import enqueue_check

router = APIRouter(tags=["webhooks"])
log = logging.getLogger(__name__)

APPROVED = {"MEDIA_APPROVED", "MEDIA_AUTO_APPROVED"}
FOLLOW_UPS = (10.0, 30.0, 90.0)


def _same_secret(given: str, expected: str) -> bool:
    """Constant-time comparison; an unset secret accepts nothing."""
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


@router.post("/webhooks/seerr", status_code=202)
async def seerr_webhook(
    settings: Settings,
    state: State,
    payload: dict[str, Any] = Body(default_factory=dict),
    authorization: str = Header(default=""),
) -> Response:
    if not _same_secret(authorization, settings.seerr.webhook_secret):
        raise Unauthorized("Wrong or missing webhook secret", code="bad_webhook_secret")
    media = payload.get("media") or {}
    if payload.get("notification_type") in APPROVED and media.get("media_type") == "movie":
        # Seerr notifies before Radarr has added the movie: check now, then again shortly after.
        state.worker.wake(follow_up_s=FOLLOW_UPS)
        return Response(status_code=202)
    return Response(status_code=204)


class ImportWebhookOut(BaseModel):
    # queued: a check is on its way · duplicate: already queued for this burst · test: Radarr/Sonarr's
    # "Test" button · ignored: another event, or no item in it · disabled: the match check is off
    result: Literal["queued", "duplicate", "test", "ignored", "disabled"]


def _item_id(payload: dict[str, Any], key: str) -> int | None:
    item = payload.get(key)
    value = item.get("id") if isinstance(item, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


async def _import(
    db: Db, settings: Settings, app: str, payload: dict[str, Any], secret: str
) -> ImportWebhookOut:
    if not _same_secret(secret, settings.match_check.webhook_secret):
        raise Unauthorized("Wrong or missing webhook secret", code="bad_webhook_secret")
    event = payload.get("eventType")
    if event == "Test":
        log.info("webhook test received", extra={"app": app})
        return ImportWebhookOut(result="test")
    if not settings.match_check.enabled:
        return ImportWebhookOut(result="disabled")
    kind, key = (mc.MOVIE, "movie") if app == "radarr" else (mc.SERIES, "series")
    manager_id = _item_id(payload, key)
    if event != "Download" or manager_id is None:
        return ImportWebhookOut(result="ignored")
    item = await enqueue_check(db, settings, kind, manager_id, "import")
    await db.commit()
    log.info("import notified", extra={"app": app, "manager_id": manager_id, "queued": item is not None})
    return ImportWebhookOut(result="queued" if item is not None else "duplicate")


@router.post("/webhooks/radarr", status_code=202, response_model=ImportWebhookOut)
async def radarr_webhook(
    db: Db,
    settings: Settings,
    payload: dict[str, Any] = Body(default_factory=dict),
    secret: str = Query(default="", max_length=256),
) -> ImportWebhookOut:
    """Radarr → Settings → Connect → Webhook, events On Import and On Upgrade."""
    return await _import(db, settings, "radarr", payload, secret)


@router.post("/webhooks/sonarr", status_code=202, response_model=ImportWebhookOut)
async def sonarr_webhook(
    db: Db,
    settings: Settings,
    payload: dict[str, Any] = Body(default_factory=dict),
    secret: str = Query(default="", max_length=256),
) -> ImportWebhookOut:
    """Sonarr → Settings → Connect → Webhook, events On Import and On Upgrade: one check per series."""
    return await _import(db, settings, "sonarr", payload, secret)
