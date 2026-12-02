"""What the AI is told to judge a disputed Plex match (#43): which of two titles a file holds.

Radarr/Sonarr say the file is one title, Plex says another. The AI gets what tells them apart (the
file's name and length, each title with its year, runtime and overview) and answers "manager",
"plex" or "unsure", with its reasoning first (the answer schema of ``adapters.ollama``). Its answer
is one piece of evidence among the others (``match_judge``), never the verdict by itself.
"""

from dataclasses import dataclass

from triage.domain.ai_prompt import LANGUAGES

MANAGER, PLEX = "manager", "plex"
CHOICES = [MANAGER, PLEX]

SYSTEM = """You check a home media library. A video file sits in a folder; two apps disagree on which
film or series it is. "manager" is the title the download manager holds (it downloaded the file for
that title, but may have grabbed the wrong release); "plex" is the title the media server guessed from
the folder and file names (it may have picked a namesake, a remake or a translation).
Decide which title the file actually is, from what tells them apart: the year and title in the file's
name, the file's length against each title's runtime (a few minutes apart is normal; a short film
for a feature-length file is not), the overviews, and your own knowledge of both titles.
The folder's name proves nothing: the manager names folders after its own title.
First write your reasoning, written in {language}, in two or three sentences.
Then answer "manager" or "plex", and give a confidence between 0 and 1.
If the evidence does not tell them apart, answer "unsure"."""


@dataclass(frozen=True)
class MatchFacts:
    """What the AI is told of a disputed match."""

    kind: str  # movie | series
    file_name: str | None
    file_minutes: int | None
    folder: str
    manager_title: str
    manager_year: int | None
    manager_runtime: int | None
    manager_overview: str | None
    manager_other_titles: tuple[str, ...]
    plex_title: str | None
    plex_year: int | None
    plex_runtime: int | None
    plex_overview: str | None

    def key(self) -> str:
        """What the answer depends on: the same facts are not asked twice."""
        return "|".join(
            str(v)
            for v in (
                self.file_name,
                self.file_minutes,
                self.manager_title,
                self.manager_year,
                self.plex_title,
                self.plex_year,
            )
        )


def _title(name: str | None, year: int | None, runtime: int | None) -> str:
    text = name or "?"
    if year:
        text += f" ({year})"
    if runtime:
        text += f", runtime {runtime} min"
    return text


def build_match_prompt(facts: MatchFacts, language: str = "en-US") -> tuple[str, str]:
    system = SYSTEM.format(language=LANGUAGES.get(language.split("-")[0], "English"))
    lines = [f"Kind: {'series' if facts.kind == 'series' else 'film'}"]
    if facts.file_name:
        lines.append(f"File name: {facts.file_name[:300]}")
    if facts.file_minutes:
        lines.append(f"File length: {facts.file_minutes} min")
    lines.append(f"Folder: {facts.folder.rstrip('/').rsplit('/', 1)[-1][:300]}")
    lines += ["", f"manager: {_title(facts.manager_title, facts.manager_year, facts.manager_runtime)}"]
    if facts.manager_other_titles:
        lines.append(f"  Also known as: {', '.join(facts.manager_other_titles[:8])[:400]}")
    if facts.manager_overview:
        lines.append(f"  Overview: {facts.manager_overview[:1200]}")
    lines += ["", f"plex: {_title(facts.plex_title, facts.plex_year, facts.plex_runtime)}"]
    if facts.plex_overview:
        lines.append(f"  Overview: {facts.plex_overview[:1200]}")
    return system, "\n".join(lines)
