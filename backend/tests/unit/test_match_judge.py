"""Which side of a wrong match is wrong (#38)."""

from triage.domain.match_judge import (
    MANAGER_WRONG,
    PLEX_WRONG,
    UNSURE,
    file_title,
    file_year,
    folder_title,
    judge,
    normalize_title,
    runtime_fit,
    stored_verdict,
    verdict_of,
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


def test_a_folder_named_like_plex_s_title_alone_does_not_blame_radarr():
    """Seven: without the file's length, the folder name is only what led Plex astray."""
    by_folder = judge(
        folder="/movies/Seven (1995)",
        manager_title="Seven Landscapes",
        plex_title="Seven",
        file_s=None,
        manager_runtime=None,
    )
    assert by_folder.verdict == PLEX_WRONG and by_folder.reasons == ("folder_names_plex",)
    nothing = judge(
        folder="/movies/Some Folder", manager_title="A", plex_title="B", file_s=None, manager_runtime=None
    )
    assert nothing.verdict == PLEX_WRONG and nothing.reasons == ()


def test_an_english_folder_name_against_a_fitting_runtime_is_plex_s_mistake():
    """Mascarade (2022): Radarr's folder carries the English title, the one Plex matched."""
    judged = judge(
        folder="/movies/movies/Masquerade (2022)",
        manager_title="Mascarade",
        plex_title="Masquerade",
        file_s=134 * 60,
        manager_runtime=135,
        plex_runtime=None,
        file_name="Masquerade (2022) WEBD 1080p.mkv",
        manager_year=2022,
        plex_year=2022,
    )
    assert judged.verdict == PLEX_WRONG
    assert set(judged.reasons) == {"folder_names_plex", "runtime_fits_manager"}


def test_a_file_named_after_plex_s_year_is_radarr_s_mistake():
    """Hellboy: Radarr holds the 2004 film, the file is "Hellboy (2019).mkv", Plex shows 2019."""
    judged = judge(
        folder="/movies/movies/Hellboy (2004)",
        manager_title="Hellboy",
        plex_title="Hellboy",
        file_s=None,
        manager_runtime=122,
        plex_runtime=121,
        file_name="Hellboy (2019).mkv",
        manager_year=2004,
        plex_year=2019,
    )
    assert judged.verdict == MANAGER_WRONG and judged.reasons == ("file_year_plex",)
    renamed = judge(
        folder="/movies/Hellboy (2004)", manager_title="Hellboy", plex_title="Hellboy", file_s=None,
        manager_runtime=None, file_name="Hellboy (2004) Bluray-1080p.mkv", manager_year=2004,
        plex_year=2019,
    )  # fmt: skip
    assert renamed.verdict == PLEX_WRONG and renamed.reasons == ("file_year_manager",)


def test_the_year_of_a_file_name():
    assert file_year("Hellboy (2019).mkv") == 2019
    assert file_year("Blade.Runner.2049.2017.1080p.BluRay.mkv") == 2017
    assert file_year("Blade Runner 2049 (2017) [2160p].mkv") == 2017
    assert file_year("/data/2001 A Space Odyssey (1968).mkv") == 1968
    assert file_year("Movie.1080p.mkv") is None and file_year(None) is None


def test_stored_judgements_are_weighed_again():
    assert stored_verdict({"verdict": UNSURE, "reasons": ["folder_names_plex", "runtime_fits_manager"]}) == (
        PLEX_WRONG
    )
    assert stored_verdict({"verdict": UNSURE, "reasons": []}) == PLEX_WRONG
    assert stored_verdict({"verdict": MANAGER_WRONG}) == MANAGER_WRONG
    assert stored_verdict(None) is None
    assert verdict_of(("runtime_far_manager", "runtime_fits_plex", "folder_names_manager")) == MANAGER_WRONG


def test_an_extended_cut_with_both_runtimes_far_is_plex_s_mistake():
    judged = judge(
        folder="/movies/X (2001)",
        manager_title="X",
        plex_title="X",
        file_s=228 * 60,
        manager_runtime=178,
        plex_runtime=178,
    )
    assert judged.verdict == PLEX_WRONG  # nothing in the file speaks against Radarr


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
    assert close.verdict == PLEX_WRONG and close.reasons == ()  # 3 min apart: no evidence


def test_the_title_the_household_asked_for_counts_against_plex():
    judged = judge(
        folder="/movies/Dune (2021)", manager_title="Dune", plex_title="Dune", file_s=None,
        manager_runtime=None, requested_manager=True,
    )  # fmt: skip
    assert judged.verdict == PLEX_WRONG and judged.reasons == ("request_names_manager",)


def test_a_file_named_after_another_title_in_radarr_s_folder_is_radarr_s_mistake():
    """Chocolat (2016): its folder holds "Rogue One - A Star Wars Story (2016).mkv", which Plex
    merged into Rogue One. The folder's name (Radarr's own) does not weigh."""
    judged = judge(
        folder="/movies/movies/Chocolat (2016)",
        manager_title="Chocolat",
        plex_title="Rogue One : A Star Wars Story",
        file_s=None,
        manager_runtime=119,
        plex_runtime=133,
        file_name="Rogue One - A Star Wars Story (2016).mkv",
        manager_year=2016,
        plex_year=2016,
    )
    assert judged.verdict == MANAGER_WRONG
    assert set(judged.reasons) == {"file_names_plex", "folder_names_manager"}


def test_a_file_named_after_one_of_radarr_s_other_titles_speaks_for_radarr():
    judged = judge(
        folder="/movies/Les Évadés (1994)", manager_title="Les Évadés", plex_title="Escape Plan",
        other_titles=("The Shawshank Redemption",), file_s=None, manager_runtime=None,
        file_name="The Shawshank Redemption (1994).mkv", manager_year=1994, plex_year=2013,
    )  # fmt: skip
    assert judged.verdict == PLEX_WRONG
    assert set(judged.reasons) == {"file_year_manager", "file_names_manager", "folder_names_manager"}


def test_alike_titles_leave_the_file_name_out():
    assert file_title("Masquerade (2022) WEBD 1080p.mkv") == "masquerade"
    assert file_title("Rogue.One.A.Star.Wars.Story.2016.2160p.mkv") == "rogue one a star wars story"
    assert file_title("Hellboy.mkv") is None


def test_a_tmdb_id_gone_from_tmdb_settles_which_side_is_wrong():
    """Mylène Farmer's Music Videos II & III: Radarr's TMDB id no longer exists, Plex's does."""
    common = {
        "folder": "/movies/Music Videos II & III (1997)",
        "manager_title": "Music Videos II & III",
        "plex_title": "Music Videos II & III",
        "file_s": 130 * 60,
        "manager_runtime": 130,
        "requested_manager": True,
    }
    gone = judge(**common, manager_gone=True)  # type: ignore[arg-type]
    assert "tmdb_gone_manager" in gone.reasons and gone.verdict == MANAGER_WRONG
    assert judge(**common, plex_gone=True).verdict == PLEX_WRONG  # type: ignore[arg-type]
    both = judge(**common, manager_gone=True, plex_gone=True)  # type: ignore[arg-type]
    assert both.verdict == verdict_of([r for r in both.reasons if not r.startswith("tmdb_gone")])


def test_the_file_s_year_outweighs_radarr_s_fitting_runtime():
    """Hellboy: Radarr holds the 2004 film (122 min), the file is "Hellboy (2019).mkv" (121 min)."""
    common = {
        "folder": "/movies/Hellboy (2004)",
        "manager_title": "Hellboy",
        "plex_title": "Hellboy",
        "file_s": 121 * 60,
        "manager_runtime": 122,
        "file_name": "Hellboy (2019).mkv",
        "manager_year": 2004,
        "plex_year": 2019,
    }
    alone = judge(**common)  # type: ignore[arg-type]  # Plex's runtime unknown: Radarr's fits, alone
    assert alone.reasons == ("file_year_plex", "runtime_fits_manager") and alone.verdict == MANAGER_WRONG
    known = judge(**common, plex_runtime=121)  # type: ignore[arg-type]
    assert known.reasons == ("file_year_plex",) and known.verdict == MANAGER_WRONG


def test_the_confidence_grows_with_the_weight_of_the_evidence():
    from triage.domain.match_judge import confidence_of

    assert confidence_of([]) == 0.5  # nothing: Plex by default, no more than a coin toss
    assert confidence_of(["file_year_plex"]) == 0.75
    assert confidence_of(["runtime_far_manager", "runtime_fits_plex", "file_year_plex"]) == 0.86
    assert confidence_of(["file_year_plex", "runtime_fits_manager"]) == 0.6  # weighs 2 against 1
    assert confidence_of(["runtime_fits_manager", "request_names_manager"]) == 0.75  # Plex wrong
    assert confidence_of(["tmdb_gone_manager"]) == 0.8
