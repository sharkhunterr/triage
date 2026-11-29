"""Settings, connection tests, and pickers (contracts/http-api.md — Settings & connections)."""

import logging
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Body
from pydantic import BaseModel, ValidationError

from triage.adapters.types import ServiceError
from triage.api.deps import AdaptersDep, Db, Owner, Settings, State
from triage.core.errors import TriageError
from triage.core.security import new_token
from triage.core.settings import AppSettings, merge_update, public_view, same_folder, save_settings
from triage.domain.ai_prompt import DEFAULT_INSTRUCTIONS
from triage.worker import queue

router = APIRouter(tags=["settings"], dependencies=[Owner])
log = logging.getLogger(__name__)

Service = Literal["radarr", "tmdb", "ollama", "seerr", "smtp", "sonarr", "plex"]


class ServiceUnavailable(TriageError):
    status_code = 503
    code = "service_unavailable"


class InvalidSettings(TriageError):
    status_code = 422


class RootFolderOut(BaseModel):
    path: str
    accessible: bool
    free_space: int | None
    is_intake: bool


class SonarrRootFolderOut(BaseModel):
    path: str
    accessible: bool
    free_space: int | None


class PlexLibraryCheck(BaseModel):
    id: str
    title: str
    type: str  # movie | show
    agent: str


class CheckOut(BaseModel):
    ok: bool
    detail: str
    latency_ms: int
    models: list[str] = []  # Ollama: the models installed at the address tested, for the picker
    libraries: list[PlexLibraryCheck] = []  # Plex: its movie and show libraries, to pick the watched ones
    root_folders: list[str] = []  # Sonarr: its root folders


class MatchWebhookSecret(BaseModel):
    """The new secret, shown this once, inside the URLs to paste into Radarr and Sonarr."""

    secret: str
    radarr_url: str
    sonarr_url: str


class WebhookSecret(BaseModel):
    secret: str


def _view(settings: AppSettings) -> dict[str, Any]:
    data = public_view(settings)
    base = settings.base_url or ""
    data["webhook_url"] = f"{base}/api/v1/webhooks/seerr"
    # Radarr and Sonarr (Connect → Webhook): the secret goes in ``?secret=``, shown only when made
    data["match_webhook_urls"] = _match_webhooks(base)
    # shown when the owner has not written their own, and to reset to
    data["ai_instructions_default"] = DEFAULT_INSTRUCTIONS
    return data


def _match_webhooks(base: str, secret: str = "") -> dict[str, str]:
    query = f"?secret={quote(secret, safe='')}" if secret else ""
    return {app: f"{base}/api/v1/webhooks/{app}{query}" for app in ("radarr", "sonarr")}


def _merged(current: AppSettings, update: dict[str, Any]) -> AppSettings:
    try:
        return merge_update(current, update)
    except ValidationError as exc:
        errors = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        raise InvalidSettings("Invalid settings", code="invalid", details={"errors": errors}) from exc


@router.get("/settings")
async def get_settings(settings: Settings) -> dict[str, Any]:
    return _view(settings)


@router.patch("/settings")
async def update_settings(
    db: Db, state: State, settings: Settings, update: dict[str, Any] = Body(...)
) -> dict[str, Any]:
    merged = _merged(settings, update)
    intake = merged.radarr.intake_root_folders
    if intake and intake != settings.radarr.intake_root_folders:
        radarr = state.adapter_factory(merged).radarr
        if radarr is not None:
            folders = [f.path for f in await radarr.root_folders()]
            unknown = [p for p in intake if not any(same_folder(p, f) for f in folders)]
            if unknown:
                raise InvalidSettings(
                    "These folders are not Radarr root folders",
                    code="unknown_root_folder",
                    details={"paths": unknown},
                )
    await _check_plex_libraries(state, settings, merged)
    await save_settings(db, merged)
    if merged.tmdb.api_key and merged.tmdb.language != settings.tmdb.language:
        await queue.enqueue(db, "refresh_titles", {})
    await db.commit()
    state.worker.wake()
    return _view(merged)


async def _check_plex_libraries(state: State, current: AppSettings, merged: AppSettings) -> None:
    """Watched libraries must be libraries Plex has (when Plex can be asked)."""
    wanted = merged.plex.libraries
    if not wanted or wanted == current.plex.libraries:
        return
    plex = state.adapter_factory(merged).plex
    if plex is None:
        return
    known = {library.id for library in await plex.libraries()}
    unknown = [i for i in wanted if i not in known]
    if unknown:
        raise InvalidSettings(
            "These libraries are not movie or show libraries of Plex",
            code="unknown_plex_library",
            details={"ids": unknown},
        )


@router.post("/settings/test/{service}", response_model=CheckOut)
async def test_service(
    service: Service, state: State, settings: Settings, update: dict[str, Any] = Body(default_factory=dict)
) -> CheckOut:
    """Test a connection, with the values being edited when given (not saved)."""
    adapters = state.adapter_factory(_merged(settings, update))
    adapter = {
        "radarr": adapters.radarr,
        "tmdb": adapters.tmdb,
        "ollama": adapters.ollama,
        "seerr": adapters.seerr,
        "smtp": adapters.mailer,
        "sonarr": adapters.sonarr,
        "plex": adapters.plex,
    }[service]
    if adapter is None:
        return CheckOut(ok=False, detail="not_configured", latency_ms=0)
    try:
        check = await adapter.check()
    except Exception as exc:  # a test always answers: the page shows why it failed
        log.exception("testing %s failed", service)
        return CheckOut(ok=False, detail=f"{exc.__class__.__name__}: {exc}", latency_ms=0)
    result = CheckOut(ok=check.ok, detail=check.detail, latency_ms=check.latency_ms)
    if not check.ok:
        return result
    try:
        if service == "ollama" and adapters.ollama:
            result.models = await adapters.ollama.models()
        elif service == "plex" and adapters.plex:
            result.libraries = [
                PlexLibraryCheck(id=lib.id, title=lib.title, type=lib.type, agent=lib.agent)
                for lib in await adapters.plex.libraries()
            ]
        elif service == "sonarr" and adapters.sonarr:
            result.root_folders = [f.path for f in await adapters.sonarr.root_folders()]
    except ServiceError as exc:
        result.ok, result.detail = False, exc.message
    return result


@router.post("/settings/webhook-secret", response_model=WebhookSecret)
async def regenerate_webhook_secret(db: Db, settings: Settings) -> WebhookSecret:
    """A new secret for the request portal's webhook — shown this once, then write-only."""
    secret = new_token()
    settings.seerr.webhook_secret = secret
    await save_settings(db, settings)
    await db.commit()
    return WebhookSecret(secret=secret)


@router.post("/settings/match-webhook-secret", response_model=MatchWebhookSecret)
async def regenerate_match_webhook_secret(db: Db, settings: Settings) -> MatchWebhookSecret:
    """A new secret for the Radarr and Sonarr webhooks of the Plex match check — shown this once."""
    secret = new_token()
    settings.match_check.webhook_secret = secret
    await save_settings(db, settings)
    await db.commit()
    urls = _match_webhooks(settings.base_url or "", secret)
    return MatchWebhookSecret(secret=secret, radarr_url=urls["radarr"], sonarr_url=urls["sonarr"])


@router.get("/sonarr/root-folders", response_model=list[SonarrRootFolderOut])
async def sonarr_root_folders(adapters: AdaptersDep) -> list[SonarrRootFolderOut]:
    if adapters.sonarr is None:
        raise ServiceUnavailable("Connect Sonarr first", code="sonarr_not_configured")
    return [
        SonarrRootFolderOut(path=f.path, accessible=f.accessible, free_space=f.free_space)
        for f in await adapters.sonarr.root_folders()
    ]


@router.get("/radarr/root-folders", response_model=list[RootFolderOut])
async def radarr_root_folders(settings: Settings, adapters: AdaptersDep) -> list[RootFolderOut]:
    if adapters.radarr is None:
        raise ServiceUnavailable("Connect Radarr first", code="radarr_not_configured")
    return [
        RootFolderOut(
            path=f.path,
            accessible=f.accessible,
            free_space=f.free_space,
            is_intake=any(same_folder(f.path, i) for i in settings.radarr.intake_root_folders),
        )
        for f in await adapters.radarr.root_folders()
    ]


@router.get("/ollama/models", response_model=list[str])
async def ollama_models(adapters: AdaptersDep) -> list[str]:
    if adapters.ollama is None:
        raise ServiceUnavailable("Set the Ollama address first", code="ollama_not_configured")
    return await adapters.ollama.models()
