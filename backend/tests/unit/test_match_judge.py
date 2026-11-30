"""Which side of a wrong match is wrong (#38)."""

from triage.domain.match_judge import (
    MANAGER_WRONG,
    PLEX_WRONG,
    UNSURE,
    folder_title,
    judge,
    normalize_title,
    runtime_fit,
)


def test_folder_titles_drop_the_year_ids_and_tags():
    assert folder_title("/movies/La Proposition (2009)") == "la proposition"
    assert folder_title("/movies/Amélie (2001) {tmdb-194} [1080p]/") == "amelie"
    assert folder_title("/tv/Fast & Furious") == "fast and furious"
    assert normalize_title("Une proposition") != normalize_title("La Proposition")  # articles kept


def test_runtimes_fit_far_or_in_between():
    assert runtime_fit(108, 108 * 60 + 20) == "fits"
    assert runtime_fit(100, 112 * 60) == "fits"  # within 12 min
    assert runtime_fit(12, 108 * 60) == "far"  # a short film for a feature-length file
    assert runtime_fit(100, 125 * 60) is None  # in between: no evidence
    assert runtime_fit(None, 6000) is None and runtime_fit(100, None) is None


def test_a_short_film_held_by_radarr_for_a_feature_length_file_is_radarr_s_mistake():
    """Une proposition (2009): Radarr holds a 12 min short, the folder and Plex say La Proposition."""
    judged = judge(
        folder="/movies/movies/La Proposition (2009)",
        manager_title="Une proposition",
        plex_title="La Proposition",
        file_s=108 * 60,
        manager_runtime=12,
        plex_runtime=108,
    )
    assert judged.verdict == MANAGER_WRONG
    assert set(judged.reasons) == {"runtime_far_manager", "runtime_fits_plex", "folder_names_plex"}


def test_plex_matched_to_a_namesake_is_plex_s_mistake():
    judged = judge(
        folder="/movies/The Grand Budapest Hotel (2014)",
        manager_title="The Grand Budapest Hotel",
        plex_title="Budapest",
        file_s=99 * 60,
        manager_runtime=100,
        plex_runtime=102,
    )
    assert judged.verdict == PLEX_WRONG
    assert judged.reasons == ("folder_names_manager",)


def test_without_runtimes_the_folder_alone_decides_and_no_evidence_is_unsure():
    by_folder = judge(
        folder="/movies/Seven (1995)",
        manager_title="Seven Landscapes",
        plex_title="Seven",
        file_s=None,
        manager_runtime=None,
    )
    assert by_folder.verdict == MANAGER_WRONG
    nothing = judge(
        folder="/movies/Some Folder", manager_title="A", plex_title="B", file_s=None, manager_runtime=None
    )
    assert nothing.verdict == UNSURE and nothing.reasons == ()


def test_an_extended_cut_with_both_runtimes_far_is_unsure():
    judged = judge(
        folder="/movies/X (2001)",
        manager_title="X",
        plex_title="X",
        file_s=228 * 60,
        manager_runtime=178,
        plex_runtime=178,
    )
    assert judged.verdict == UNSURE


def test_when_both_runtimes_fit_the_much_closer_one_counts():
    """Pinocchio (2022): the file runs 1 h 45 — Disney's (1 h 45), not del Toro's (1 h 57)."""
    judged = judge(
        folder="/movies/Pinocchio (2022)",
        manager_title="Pinocchio",
        plex_title="Pinocchio par Guillermo del Toro",
        file_s=105 * 60,
        manager_runtime=105,
        plex_runtime=117,
    )
    assert judged.verdict == PLEX_WRONG
    assert set(judged.reasons) == {"runtime_closer_manager", "folder_names_manager"}
    close = judge(
        folder="/m/A (2000)", manager_title="B", plex_title="C", file_s=100 * 60, manager_runtime=100,
        plex_runtime=103,
    )  # fmt: skip
    assert close.verdict == UNSURE  # 3 min apart: no evidence


def test_the_title_the_household_asked_for_counts_against_plex():
    judged = judge(
        folder="/movies/Dune (2021)", manager_title="Dune", plex_title="Dune", file_s=None,
        manager_runtime=None, requested_manager=True,
    )  # fmt: skip
    assert judged.verdict == PLEX_WRONG and judged.reasons == ("request_names_manager",)
