"""The comparison behind the Plex match check (research R3, R4): pure, ids decide, titles never."""

from dataclasses import replace

from triage.adapters.types import ExternalIds, PlexItem, PlexLibrary
from triage.domain import match_check as mc
from triage.domain.match_check import LibraryIndex, ManagerItem, RequestRef, build_chain, compare
from triage.domain.paths import Mapping

FILMS = PlexLibrary("1", "Films", "movie", "tv.plex.agents.movie", ("/data/movies",))
SERIES = PlexLibrary("2", "Séries", "show", "tv.plex.agents.series", ("/data/tv",))
MAPPINGS = [Mapping("/data/movies", "/movies"), Mapping("/data/tv", "/tv")]


def plex_movie(
    rk: str, title: str, year: int | None, *folders: str, guid: str = "", **ids: object
) -> PlexItem:
    return PlexItem(
        rating_key=rk,
        library_id="1",
        type="movie",
        title=title,
        year=year,
        guid=guid or f"plex://movie/{rk}",
        ids=ExternalIds(**ids),  # type: ignore[arg-type]
        folders=folders,
    )


def plex_show(rk: str, title: str, year: int | None, folder: str, **ids: object) -> PlexItem:
    return PlexItem(rk, "2", "show", title, year, f"plex://show/{rk}", ExternalIds(**ids), (folder,))  # type: ignore[arg-type]


def movie(
    title: str = "Dune", year: int = 2021, folder: str = "/movies/Dune (2021)", **ids: object
) -> ManagerItem:
    return ManagerItem(mc.MOVIE, 12, title, year, ExternalIds(**ids), folder)  # type: ignore[arg-type]


def series(title: str, year: int, folder: str, **ids: object) -> ManagerItem:
    return ManagerItem(mc.SERIES, 5, title, year, ExternalIds(**ids), folder)  # type: ignore[arg-type]


def check(item: ManagerItem, *plex: PlexItem, request: RequestRef | None = None) -> mc.Outcome:
    index = LibraryIndex.build([FILMS, SERIES], list(plex))
    return compare(build_chain(item, request, index, MAPPINGS))


DUNE = plex_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631, imdb="tt1160419")


def test_correct_by_tmdb():
    outcome = check(
        movie(tmdb=438631), plex_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631)
    )
    assert (outcome.kind, outcome.request_mismatch) == (mc.CORRECT, False)
    assert {"kind": "tmdb", "manager": 438631, "plex": 438631, "equal": True} in outcome.facts["compared"]


def test_correct_by_imdb_alone():
    plex = plex_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", imdb="tt1160419")
    assert check(movie(tmdb=438631, imdb="tt1160419"), plex).kind == mc.CORRECT


def test_correct_by_tvdb():
    office = series("The Office (US)", 2005, "/tv/The Office (US)", tvdb=73244, tmdb=2316)
    plex = plex_show("201", "The Office (US)", 2005, "/data/tv/The Office (US)", tvdb=73244)
    assert check(office, plex).kind == mc.CORRECT


def test_one_shared_id_is_enough_even_when_another_differs():
    plex = plex_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", tmdb=438631, imdb="tt0000001")
    assert check(movie(tmdb=438631, imdb="tt1160419"), plex).kind == mc.CORRECT


def test_wrong_match():
    plex = plex_movie("102", "Dune", 1984, "/data/movies/Dune (2021)", tmdb=841, imdb="tt0087182")
    outcome = check(movie(tmdb=438631, imdb="tt1160419"), plex)
    assert outcome.kind == mc.WRONG_MATCH
    assert (
        outcome.facts["plex_items"][0]["title"] == "Dune" and outcome.facts["plex_items"][0]["year"] == 1984
    )
    assert all(not c["equal"] for c in outcome.facts["compared"])


def test_unmatched():
    plex = plex_movie("103", "Dune 2021", None, "/data/movies/Dune (2021)", guid="local://103")
    assert check(movie(tmdb=438631), plex).kind == mc.UNMATCHED
    legacy_none = plex_movie(
        "103", "Dune", None, "/data/movies/Dune (2021)", guid="com.plexapp.agents.none://x"
    )
    assert check(movie(tmdb=438631), legacy_none).kind == mc.UNMATCHED


def test_not_in_plex_yet_inside_a_watched_library():
    outcome = check(movie(tmdb=438631))
    assert outcome.kind == mc.NOT_IN_PLEX
    assert outcome.facts["plex_folder"] == "/data/movies/Dune (2021)"


def test_folder_not_found_outside_every_watched_library():
    outcome = check(movie(tmdb=438631, folder="/elsewhere/Dune (2021)"), DUNE)
    assert outcome.kind == mc.FOLDER_NOT_FOUND
    assert outcome.facts["reason"] == "outside_watched_libraries"


def test_a_series_is_never_found_in_a_movie_library():
    show = series("Dune", 2021, "/movies/Dune (2021)", tvdb=1)
    assert check(show, DUNE).kind == mc.FOLDER_NOT_FOUND


def test_split_two_items_in_one_folder():
    one = plex_movie("105", "Kill Bill: Vol. 1", 2003, "/data/movies/Kill Bill (2003)", tmdb=24)
    two = plex_movie("106", "Kill Bill: Vol. 2", 2004, "/data/movies/Kill Bill (2003)", tmdb=393)
    outcome = check(movie("Kill Bill: Vol. 1", 2003, "/movies/Kill Bill (2003)", tmdb=24), one, two)
    assert outcome.kind == mc.SPLIT
    assert {i["rating_key"] for i in outcome.facts["plex_items"]} == {"105", "106"}


def test_merged_one_item_over_two_folders():
    merged = plex_movie(
        "104",
        "Halloween",
        2018,
        "/data/movies/Halloween (2018)",
        "/data/movies/Halloween (2007)",
        tmdb=424139,
    )
    outcome = check(movie("Halloween", 2018, "/movies/Halloween (2018)", tmdb=424139), merged)
    assert outcome.kind == mc.MERGED
    assert outcome.facts["other_folders"] == ["/data/movies/Halloween (2007)"]


def test_a_file_in_a_subfolder_of_the_movie_is_not_a_merge():
    plex = plex_movie(
        "101", "Dune", 2021, "/data/movies/Dune (2021)", "/data/movies/Dune (2021)/Extras", tmdb=438631
    )
    assert check(movie(tmdb=438631), plex).kind == mc.CORRECT


def test_cannot_verify_without_an_id_kind_on_both_sides():
    plex = plex_movie("101", "Dune", 2021, "/data/movies/Dune (2021)", imdb="tt1160419")
    assert check(movie(tmdb=438631), plex).kind == mc.CANNOT_VERIFY


def test_the_request_is_compared_apart_from_the_outcome():
    asked_else = RequestRef(tmdb_id=841, requested_by="Alice")
    correct = check(movie(tmdb=438631), DUNE, request=asked_else)
    assert (correct.kind, correct.request_mismatch) == (mc.CORRECT, True)
    assert correct.facts["request"] == {"tmdb_id": 841, "title": None, "requested_by": "Alice"}

    wrong_plex = plex_movie("102", "Dune", 1984, "/data/movies/Dune (2021)", tmdb=841)
    same = check(movie(tmdb=438631), wrong_plex, request=RequestRef(tmdb_id=438631))
    assert (same.kind, same.request_mismatch) == (mc.WRONG_MATCH, False)
    assert check(movie(tmdb=438631), DUNE).request_mismatch is False  # no request: nothing to compare


def test_titles_and_years_never_decide_a_remake():
    # same title, same year in Plex, but another film: wrong
    lookalike = plex_movie("102", "The Thing", 2011, "/data/movies/The Thing (2011)", tmdb=1091)
    thing = movie("The Thing", 2011, "/movies/The Thing (2011)", tmdb=60935)
    assert check(thing, lookalike).kind == mc.WRONG_MATCH
    # another title and year in Plex (a translated title), same id: correct
    translated = plex_movie("102", "La Chose", 1982, "/data/movies/The Thing (2011)", tmdb=60935)
    assert check(thing, translated).kind == mc.CORRECT


def test_titles_never_decide_a_us_uk_series_pair():
    office_us = series("The Office", 2005, "/tv/The Office", tvdb=73244)
    office_uk = plex_show("202", "The Office", 2005, "/data/tv/The Office", tvdb=78107)
    assert check(office_us, office_uk).kind == mc.WRONG_MATCH


def test_the_facts_tell_the_whole_chain():
    outcome = check(movie(tmdb=438631, imdb="tt1160419"), DUNE, request=RequestRef(438631, "Léo"))
    facts = outcome.facts
    assert facts["manager"] == {
        "kind": "movie",
        "id": 12,
        "title": "Dune",
        "year": 2021,
        "ids": {"tmdb": 438631, "imdb": "tt1160419", "tvdb": None},
        "folder": "/movies/Dune (2021)",
        "runtime": None,
        "file_s": None,
        "poster_url": None,
        "file_name": None,
        "web_slug": None,
    }
    assert facts["plex_folder"] == "/data/movies/Dune (2021)"
    assert facts["mapping"] == {"plex_prefix": "/data/movies", "manager_prefix": "/movies"}
    assert facts["libraries"] == ["1"]
    assert facts["plex_items"][0]["ids"] == {"tmdb": 438631, "imdb": "tt1160419", "tvdb": None}


def test_without_a_mapping_the_folder_is_compared_as_is():
    item = ManagerItem(mc.MOVIE, 1, "Dune", 2021, ExternalIds(tmdb=438631), "/data/movies/Dune (2021)/")
    index = LibraryIndex.build([FILMS], [DUNE])
    chain = build_chain(item, None, index, [])
    assert chain.mapping is None and chain.plex_folder == "/data/movies/Dune (2021)"
    assert compare(chain).kind == mc.CORRECT


def test_the_index_finds_items_by_folder_and_below():
    index = LibraryIndex.build([FILMS], [DUNE])
    assert index.items_in("/data/movies/Dune (2021)", "movie") == (DUNE,)
    assert index.items_in("/data/movies", "movie") == (DUNE,)
    assert index.items_in("/data/movies/Dune", "movie") == ()
    assert index.items_in("/data/movies/Dune (2021)", "show") == ()
    assert index.covers("/data/movies/Anything", "movie") and not index.covers("/data/tv/x", "movie")


def test_no_id_to_compare_but_the_same_title_and_year_is_probably_right():
    """Baptiste Lecaplain - Origines: Plex holds only a TVDB id, Radarr a TMDB one."""
    item = movie("Baptiste Lecaplain : Origines", 2022, "/movies/Origines (2022)", tmdb=1018494)
    same = plex_movie("101", "Baptiste Lecaplain - Origines", 2023, "/data/movies/Origines (2022)", tvdb=1)
    assert (check(item, same).kind, check(item, same).facts["reason"]) == (mc.CANNOT_VERIFY, mc.TITLES_AGREE)
    other = plex_movie("101", "Origines", 2022, "/data/movies/Origines (2022)", tvdb=1)
    assert check(item, other).facts["reason"] == "no_shared_id_kind"
    years_apart = plex_movie(
        "101", "Baptiste Lecaplain Origines", 2019, "/data/movies/Origines (2022)", tvdb=1
    )
    assert check(item, years_apart).facts["reason"] == "no_shared_id_kind"


def test_tmdb_s_word_on_both_titles_enters_the_judgement():
    item = ManagerItem(
        mc.MOVIE, 12, "Hellboy", 2004, ExternalIds(tmdb=11253), "/movies/Hellboy (2004)",
        runtime=122, file_s=121 * 60, file_name="Hellboy (2019).mkv",
    )  # fmt: skip
    plex = plex_movie("101", "Hellboy", 2019, "/data/movies/Hellboy (2004)", tmdb=456740)
    index = LibraryIndex.build([FILMS], [plex])
    chain = build_chain(item, None, index, MAPPINGS)
    alone = compare(chain).facts["judge"]  # Radarr's fitting runtime weighs less than the file's year
    assert (alone["verdict"], alone["reasons"]) == (
        "manager_wrong",
        ["file_year_plex", "runtime_fits_manager"],
    )
    told = compare(replace(chain, tmdb=mc.TmdbFacts(plex_runtime=121)))
    assert told.facts["judge"]["verdict"] == "manager_wrong"
    assert told.facts["judge"]["plex_runtime"] == 121
    assert told.facts["judge"]["reasons"] == ["file_year_plex"]  # both runtimes fit: no runtime hint
    gone = compare(replace(chain, tmdb=mc.TmdbFacts(manager_gone=True)))
    assert "tmdb_gone_manager" in gone.facts["judge"]["reasons"]


def test_a_merged_item_tells_why_and_what_settles_it():
    """Soyez sympas (a leftover copy), Chocolat (the file of another title), two titles Plex joined,
    and Rogue One (another folder joined Plex's right item)."""
    dune = movie(tmdb=438631)
    owners = {"/data/movies/Dune (2021)": mc.Owner(12, "Dune", 2021)}
    joined = plex_movie("101", "Dune", 1984, "/data/movies/Dune (2021)", "/data/movies/Dune (1984)", tmdb=841)
    index = LibraryIndex.build([FILMS], [joined])
    chain = build_chain(dune, None, index, MAPPINGS)
    assert "merge" not in compare(chain).facts  # without Radarr's folders, no cause told

    stray = compare(replace(chain, owners=owners)).facts["merge"]
    assert stray["cause"] == mc.STRAY
    assert stray["others"] == [{"folder": "/data/movies/Dune (1984)", "owner": None}]

    both = {**owners, "/data/movies/Dune (1984)": mc.Owner(13, "Dune", 1984)}
    merged = compare(replace(chain, owners=both)).facts
    assert merged["judge"]["verdict"] == "plex_wrong"  # nothing in the file speaks against Radarr
    assert merged["merge"]["cause"] == mc.PLEX_MERGED
    assert merged["merge"]["others"][0]["owner"] == {"id": 13, "title": "Dune", "year": 1984}

    wrong_file = compare(replace(chain, owners=both, tmdb=mc.TmdbFacts(manager_gone=True))).facts
    assert wrong_file["merge"]["cause"] == mc.FILE_OF_OTHER

    right = plex_movie(
        "101", "Dune", 2021, "/data/movies/Dune (2021)", "/data/movies/Dune (1984)", tmdb=438631
    )
    chain = build_chain(dune, None, LibraryIndex.build([FILMS], [right]), MAPPINGS)
    assert compare(replace(chain, owners=both)).facts["merge"]["cause"] == mc.JOINED_BY
