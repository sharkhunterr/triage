"""Settings of the Plex match check (US5): Plex and Sonarr connections, watched libraries, path
mappings with their preview, the match check section and its webhook secret."""

from httpx import AsyncClient

from tests.conftest import Env
from tests.fakes.plex import FakePlex
from tests.fakes.sonarr import FakeSonarr


def connect(env: Env) -> tuple[FakePlex, FakeSonarr]:
    env.fakes.plex = FakePlex()
    env.fakes.sonarr = FakeSonarr()
    return env.fakes.plex, env.fakes.sonarr


async def test_new_secrets_are_write_only(owner: AsyncClient):
    response = await owner.patch(
        "/api/v1/settings",
        json={
            "plex": {"url": "http://plex.lan:32400/", "token": "plex-token-123"},
            "sonarr": {"url": " http://sonarr.lan:8989 ", "api_key": "sonarr-key-456"},
            "match_check": {"webhook_secret": "hook-secret-789"},
        },
    )
    assert response.status_code == 200, response.text
    for text in (response.text, (await owner.get("/api/v1/settings")).text):
        for secret in ("plex-token-123", "sonarr-key-456", "hook-secret-789"):
            assert secret not in text
    view = (await owner.get("/api/v1/settings")).json()
    assert view["plex"] == {"url": "http://plex.lan:32400", "token": {"set": True}, "libraries": []}
    assert view["sonarr"] == {"url": "http://sonarr.lan:8989", "api_key": {"set": True}}
    assert view["match_check"] == {
        "enabled": False,
        "correction_mode": "fix_on_click",
        "wait_window_min": 120,
        "frames": 10,
        "poster_mode": "report",
        "webhook_secret": {"set": True},
    }
    assert view["path_mappings"] == []
    # kept when absent, cleared when empty
    await owner.patch("/api/v1/settings", json={"plex": {"url": "http://plex:32400"}})
    assert (await owner.get("/api/v1/settings")).json()["plex"]["token"] == {"set": True}
    await owner.patch("/api/v1/settings", json={"plex": {"token": ""}})
    assert (await owner.get("/api/v1/settings")).json()["plex"]["token"] == {"set": False}


async def test_the_match_webhook_secret_is_shown_once_with_the_urls(owner: AsyncClient):
    await owner.patch("/api/v1/settings", json={"base_url": "http://triage.lan:9393"})
    view = (await owner.get("/api/v1/settings")).json()
    assert view["match_webhook_urls"] == {
        "radarr": "http://triage.lan:9393/api/v1/webhooks/radarr",
        "sonarr": "http://triage.lan:9393/api/v1/webhooks/sonarr",
    }
    made = (await owner.post("/api/v1/settings/match-webhook-secret")).json()
    assert len(made["secret"]) >= 32
    assert made["radarr_url"] == f"http://triage.lan:9393/api/v1/webhooks/radarr?secret={made['secret']}"
    assert made["sonarr_url"] == f"http://triage.lan:9393/api/v1/webhooks/sonarr?secret={made['secret']}"
    again = await owner.get("/api/v1/settings")
    assert again.json()["match_check"]["webhook_secret"] == {"set": True}
    assert made["secret"] not in again.text


async def test_match_check_values_are_validated(owner: AsyncClient):
    for bad in (
        {"match_check": {"wait_window_min": 5}},
        {"match_check": {"wait_window_min": 2000}},
        {"match_check": {"correction_mode": "always"}},
        {"path_mappings": [{"plex_prefix": "data/movies", "manager_prefix": "/movies"}]},
        {"path_mappings": [{"plex_prefix": "/data/movies", "manager_prefix": ""}]},
    ):
        response = await owner.patch("/api/v1/settings", json=bad)
        assert response.status_code == 422, bad
    ok = await owner.patch(
        "/api/v1/settings",
        json={
            "match_check": {"enabled": True, "correction_mode": "report", "wait_window_min": 30},
            "path_mappings": [{"plex_prefix": " /data/movies/ ", "manager_prefix": "/movies//"}],
        },
    )
    assert ok.status_code == 200
    assert ok.json()["path_mappings"] == [{"plex_prefix": "/data/movies", "manager_prefix": "/movies"}]
    assert ok.json()["match_check"]["correction_mode"] == "report"


async def test_connection_tests_list_libraries_and_root_folders(owner: AsyncClient, env: Env):
    plex, sonarr = connect(env)
    check = (await owner.post("/api/v1/settings/test/plex", json={})).json()
    assert check["ok"] and check["detail"] == "Plex 1.41.3"
    assert check["libraries"] == [
        {"id": "1", "title": "Films", "type": "movie", "agent": "tv.plex.agents.movie"},
        {"id": "2", "title": "Séries", "type": "show", "agent": "tv.plex.agents.series"},
    ]
    check = (await owner.post("/api/v1/settings/test/sonarr", json={})).json()
    assert check["ok"] and check["root_folders"] == ["/tv"]

    plex.down = sonarr.down = True
    for service in ("plex", "sonarr"):
        down = (await owner.post(f"/api/v1/settings/test/{service}", json={})).json()
        assert not down["ok"] and down["libraries"] == [] and down["root_folders"] == []

    env.fakes.plex = env.fakes.sonarr = None
    for service in ("plex", "sonarr"):
        missing = (await owner.post(f"/api/v1/settings/test/{service}", json={})).json()
        assert (missing["ok"], missing["detail"]) == (False, "not_configured")


async def test_watched_libraries_must_exist_in_plex(owner: AsyncClient, env: Env):
    connect(env)
    bad = await owner.patch("/api/v1/settings", json={"plex": {"libraries": ["1", "42"]}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unknown_plex_library"
    assert bad.json()["error"]["details"]["ids"] == ["42"]
    ok = await owner.patch("/api/v1/settings", json={"plex": {"libraries": ["2", "1", "1"]}})
    assert ok.json()["plex"]["libraries"] == ["1", "2"]
    libraries = (await owner.get("/api/v1/plex/libraries")).json()
    assert [(lib["id"], lib["watched"]) for lib in libraries] == [("1", True), ("2", True)]
    await owner.patch("/api/v1/settings", json={"plex": {"libraries": ["1"]}})
    libraries = (await owner.get("/api/v1/plex/libraries")).json()
    assert [(lib["id"], lib["type"], lib["watched"]) for lib in libraries] == [
        ("1", "movie", True),
        ("2", "show", False),
    ]


async def test_pickers_need_their_service(owner: AsyncClient, env: Env):
    for path in ("/api/v1/plex/libraries", "/api/v1/sonarr/root-folders"):
        response = await owner.get(path)
        assert response.status_code == 503, path
    connect(env)
    folders = (await owner.get("/api/v1/sonarr/root-folders")).json()
    assert folders == [{"path": "/tv", "accessible": True, "free_space": None}]


async def test_path_preview_with_and_without_a_plex_item(owner: AsyncClient, env: Env):
    plex, sonarr = connect(env)
    assert env.fakes.radarr is not None
    env.fakes.radarr.add(1, "Dune", folder="/movies", year=2021, tmdb_id=438631)
    plex.add_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631)
    await owner.patch(
        "/api/v1/settings",
        json={"path_mappings": [{"plex_prefix": "/data/movies", "manager_prefix": "/movies"}]},
    )

    found = (
        await owner.post(
            "/api/v1/plex/path-preview", json={"manager": "radarr", "path": "/movies/Dune (2021)/"}
        )
    ).json()
    assert found["path"] == "/movies/Dune (2021)"
    assert found["plex_path"] == "/data/movies/Dune (2021)"
    assert found["manager_path"] == "/movies/Dune (2021)"
    assert found["mapping"] == {"plex_prefix": "/data/movies", "manager_prefix": "/movies"}
    assert found["plex_item"] == {"rating_key": "101", "title": "Dune", "year": 2021, "library_id": "1"}

    # no path given: one of Radarr's movies is the example
    example = (await owner.post("/api/v1/plex/path-preview", json={"manager": "radarr"})).json()
    assert example["path"] == "/movies/Dune (2021)" and example["plex_item"]["rating_key"] == "101"

    missing = (
        await owner.post(
            "/api/v1/plex/path-preview", json={"manager": "radarr", "path": "/movies/Heat (1995)"}
        )
    ).json()
    assert missing["plex_path"] == "/data/movies/Heat (1995)" and missing["plex_item"] is None

    # the mappings being edited, not saved yet
    unsaved = (
        await owner.post(
            "/api/v1/plex/path-preview",
            json={
                "manager": "sonarr",
                "path": "/tv/The Office (US)",
                "path_mappings": [{"plex_prefix": "/data/tv", "manager_prefix": "/tv"}],
            },
        )
    ).json()
    assert unsaved["plex_path"] == "/data/tv/The Office (US)" and unsaved["plex_item"] is None
    sonarr.add(1, "The Office (US)", folder="/tv", tvdb=73244)
    plex.add_show("201", "The Office (US)", 2005, "/tv/The Office (US)", tvdb=73244)
    identity = (await owner.post("/api/v1/plex/path-preview", json={"manager": "sonarr"})).json()
    assert identity["mapping"] is None and identity["plex_item"]["rating_key"] == "201"


async def test_path_preview_needs_plex(owner: AsyncClient):
    response = await owner.post("/api/v1/plex/path-preview", json={"manager": "radarr", "path": "/movies/x"})
    assert response.status_code == 503 and response.json()["error"]["code"] == "plex_not_configured"


async def test_new_endpoints_need_the_owner_and_the_csrf_header(owner: AsyncClient, env: Env):
    connect(env)
    no_csrf = await owner.post(
        "/api/v1/plex/path-preview", json={"manager": "radarr"}, headers={"X-Triage-CSRF": ""}
    )
    assert no_csrf.status_code == 403
    secret = await owner.post("/api/v1/settings/match-webhook-secret", headers={"X-Triage-CSRF": ""})
    assert secret.status_code == 403
    owner.cookies.clear()
    for method, path in (
        ("GET", "/api/v1/plex/libraries"),
        ("GET", "/api/v1/sonarr/root-folders"),
        ("POST", "/api/v1/plex/path-preview"),
        ("POST", "/api/v1/settings/test/plex"),
        ("POST", "/api/v1/settings/match-webhook-secret"),
    ):
        response = await owner.request(method, path, json={"manager": "radarr"})
        assert response.status_code == 401, path


async def test_service_addresses_must_be_http(owner: AsyncClient):
    """The Plex address becomes the "Open in Plex" link: never a javascript: or file: URL."""
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "plex.lan:32400"):
        for section in ("plex", "sonarr"):
            response = await owner.patch("/api/v1/settings", json={section: {"url": bad}})
            assert response.status_code == 422, (section, bad)
    ok = await owner.patch(
        "/api/v1/settings", json={"plex": {"url": "https://plex.lan:32400/"}, "sonarr": {"url": ""}}
    )
    assert ok.json()["plex"]["url"] == "https://plex.lan:32400"


async def test_the_preview_path_is_bounded(owner: AsyncClient, env: Env):
    connect(env)
    response = await owner.post(
        "/api/v1/plex/path-preview", json={"manager": "radarr", "path": "/" + "a" * 2000}
    )
    assert response.status_code == 422
