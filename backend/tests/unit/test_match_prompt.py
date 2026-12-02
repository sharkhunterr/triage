"""What the AI is told to judge a disputed Plex match (#43)."""

from triage.domain.match_prompt import CHOICES, MatchFacts, build_match_prompt

FACTS = MatchFacts(
    kind="movie",
    file_name="Budapest (2018).mkv",
    file_minutes=102,
    folder="/movies/movies/Budapest (2018)/",
    manager_title="The Grand Budapest Hotel",
    manager_year=2014,
    manager_runtime=100,
    manager_overview="A concierge and his lobby boy.",
    manager_other_titles=("Grand Budapest Hotel",),
    plex_title="Budapest",
    plex_year=2018,
    plex_runtime=102,
    plex_overview="Two friends open a bachelor-party agency in Budapest.",
)


def test_the_prompt_tells_what_sets_the_two_titles_apart():
    system, user = build_match_prompt(FACTS, "fr-FR")
    assert "written in French" in system and "The folder's name proves nothing" in system
    assert "File name: Budapest (2018).mkv" in user and "File length: 102 min" in user
    assert "Folder: Budapest (2018)" in user
    assert "manager: The Grand Budapest Hotel (2014), runtime 100 min" in user
    assert "Also known as: Grand Budapest Hotel" in user
    assert "plex: Budapest (2018), runtime 102 min" in user
    assert "bachelor-party" in user
    assert CHOICES == ["manager", "plex"]


def test_the_same_facts_are_not_asked_twice():
    from dataclasses import replace

    assert FACTS.key() == replace(FACTS, plex_overview="other words").key()
    assert FACTS.key() != replace(FACTS, file_name="Budapest.2018.1080p.mkv").key()
