"""The naming tip (002 US6, research R6): Radarr and Sonarr folder formats with or without the id
Plex matches on."""

import pytest

from triage.domain.health import has_plex_id_hint


@pytest.mark.parametrize(
    ("folder_format", "expected"),
    [
        ("{Movie Title} ({Release Year})", False),
        ("{Movie Title} ({Release Year}) {tmdb-{TmdbId}}", True),
        ("{Movie CleanTitle} ({Release Year}) {imdb-{ImdbId}}", True),
        ("{Movie Title} ({Release Year}) [tmdbid-{TmdbId}]", False),  # the Jellyfin form: not read by Plex
        ("{Movie Title} {TMDB-{TMDBID}}", True),
        ("", False),
        (None, False),
    ],
)
def test_radarr_formats(folder_format: str | None, expected: bool) -> None:
    assert has_plex_id_hint("radarr", folder_format) is expected


@pytest.mark.parametrize(
    ("folder_format", "expected"),
    [
        ("{Series TitleYear}", False),
        ("{Series TitleYear} {tvdb-{TvdbId}}", True),
        ("{Series TitleYear} {tmdb-{TmdbId}}", True),
        ("{Series Title} {imdb-{ImdbId}}", True),
        ("{Series Title} [tvdbid-{TvdbId}]", False),
    ],
)
def test_sonarr_formats(folder_format: str, expected: bool) -> None:
    assert has_plex_id_hint("sonarr", folder_format) is expected
