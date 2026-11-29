"""Path mappings between what Plex sees and what Radarr/Sonarr see (research R5)."""

import pytest

from triage.domain.paths import Mapping, normalize, to_manager, to_plex, translate

MOVIES = Mapping(plex_prefix="/data/movies", manager_prefix="/movies")
TV = Mapping(plex_prefix="/data/tv", manager_prefix="/tv")
NESTED = Mapping(plex_prefix="/mnt/plex/films-4k", manager_prefix="/movies/4k")


def test_without_a_mapping_paths_are_kept():
    assert to_plex("/movies/Dune (2021)", []) == "/movies/Dune (2021)"
    assert to_manager("/movies/Dune (2021)", []) == "/movies/Dune (2021)"
    assert translate("/movies/Dune (2021)", [], to="plex") == ("/movies/Dune (2021)", None)


def test_both_directions():
    assert to_plex("/movies/Dune (2021)", [MOVIES, TV]) == "/data/movies/Dune (2021)"
    assert to_manager("/data/movies/Dune (2021)", [MOVIES, TV]) == "/movies/Dune (2021)"
    assert to_plex("/tv/The Office (US)", [MOVIES, TV]) == "/data/tv/The Office (US)"
    assert to_manager("/data/tv/The Office (US)", [MOVIES, TV]) == "/tv/The Office (US)"


def test_the_prefix_itself_is_mapped():
    assert to_plex("/movies", [MOVIES]) == "/data/movies"
    assert to_manager("/data/movies/", [MOVIES]) == "/movies"


def test_the_longest_prefix_wins_whatever_the_order():
    for mappings in ([MOVIES, NESTED], [NESTED, MOVIES]):
        assert translate("/movies/4k/Dune (2021)", mappings, to="plex") == (
            "/mnt/plex/films-4k/Dune (2021)",
            NESTED,
        )
        assert translate("/movies/Dune (2021)", mappings, to="plex") == ("/data/movies/Dune (2021)", MOVIES)


def test_trailing_slashes_do_not_matter():
    mapping = Mapping(plex_prefix="/data/movies/", manager_prefix="/movies/")
    assert to_plex("/movies/Dune (2021)/", [mapping]) == "/data/movies/Dune (2021)"
    assert normalize("/movies/Dune (2021)/") == "/movies/Dune (2021)"
    assert normalize("/") == "/"


def test_a_prefix_never_matches_part_of_a_folder_name():
    assert to_plex("/movies2/Dune (2021)", [MOVIES]) == "/movies2/Dune (2021)"
    assert to_manager("/data/movies-old/Heat", [MOVIES]) == "/data/movies-old/Heat"


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("  /movies//Dune (2021)/ ", "/movies/Dune (2021)"),
        ("/movies/./Dune", "/movies/Dune"),
        ("/movies/films/../Dune", "/movies/Dune"),
        ("D:\\Films\\Dune (2021)", "D:/Films/Dune (2021)"),
        ("", ""),
    ],
)
def test_normalize(raw: str, clean: str):
    assert normalize(raw) == clean


def test_comparison_is_case_sensitive():
    assert to_plex("/Movies/Dune", [MOVIES]) == "/Movies/Dune"
