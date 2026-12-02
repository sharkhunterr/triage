"""Which side of a wrong match is wrong (#38), as a pure function.

A wrong match only says that Radarr/Sonarr and Plex point to different titles. Plex guesses its
title from the folder and file names; Radarr/Sonarr hold the id of the title that was asked for. So
Plex is the wrong side, unless the file's own length speaks against Radarr/Sonarr (an old match to a
short film of the same name, a file named after another year's title) and the evidence against them
outweighs the rest. The folder name is
no proof either way: Radarr names folders after its title's original or English name, which is often
what led Plex astray (Mascarade, folder "Masquerade (2022)"). The same evidence tells whether the
file of a folder Plex merged into another title's item is that other title (Chocolat's folder
holding a Rogue One file). The verdict is a hint
for the owner and a brake on automatic corrections, never a reason to write to Radarr or Sonarr
(Constitution I).
"""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

MANAGER_WRONG = "manager_wrong"  # Radarr/Sonarr probably hold the wrong title: fix it there
PLEX_WRONG = "plex_wrong"  # the evidence agrees with Radarr/Sonarr: Plex's Fix Match is the fix
UNSURE = "unsure"  # earlier versions' tie: read again from its reasons (verdict_of)

# The file itself (its length, the title and year in its name) says which title it is. The folder
# name is shown but does not weigh: Radarr/Sonarr name folders after their own title (or its
# original or English name), whatever the file holds. The request names the title asked for.
FILE_AGAINST_MANAGER = frozenset(
    {"runtime_far_manager", "runtime_fits_plex", "runtime_closer_plex", "file_year_plex", "file_names_plex"}
)
# A TMDB id that TMDB no longer knows (a deleted or merged entry) settles it: that side is wrong,
# and a Plex fix to it would fail (Mylène Farmer's Music Videos II & III)
GONE_MANAGER, GONE_PLEX = "tmdb_gone_manager", "tmdb_gone_plex"
FILE_AGAINST_PLEX = frozenset(
    {
        "runtime_far_plex",
        "runtime_fits_manager",
        "runtime_closer_manager",
        "file_year_manager",
        "file_names_manager",
    }
)
# the AI's word on which title the file is (#43): one more piece of evidence, never the verdict alone
AI_MANAGER, AI_PLEX = "ai_names_manager", "ai_names_plex"
AGAINST_MANAGER = FILE_AGAINST_MANAGER | {AI_PLEX}
AGAINST_PLEX = FILE_AGAINST_PLEX | {"request_names_manager", AI_MANAGER}
FOLDER = frozenset({"folder_names_plex", "folder_names_manager"})  # shown, not weighed
SIMILAR = 0.7  # two titles this alike (a translation, a namesake): the file name cannot tell them apart

FIT_MIN, FIT_SHARE = 12, 0.15  # a runtime within 12 min or 15 % of the file fits
FAR_MIN, FAR_SHARE = 20, 0.30  # beyond 20 min and 30 % it is another title
CLOSER_MIN = 6  # both fit, but one is closer to the file by at least this many minutes

_GROUPS = re.compile(r"\{[^}]*\}|\[[^\]]*\]")  # {tmdb-…}, [1080p] …
_YEAR_TAIL = re.compile(r"\s*\((?:19|20)\d{2}\).*$")
_YEAR_IN_PARENS = re.compile(r"\((19\d{2}|20\d{2})\)")
_YEAR = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")
_EXTENSION = re.compile(r"\.[A-Za-z0-9]{2,4}$")


def normalize_title(value: str) -> str:
    """Casefolded, without accents or punctuation; articles kept ("La …" is not "Une …")."""
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    text = text.casefold().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def folder_title(folder: str) -> str:
    """The title a folder is named after: "La Proposition (2009) {tmdb-18240}" → "la proposition"."""
    name = folder.rstrip("/").rsplit("/", 1)[-1]
    return normalize_title(_YEAR_TAIL.sub("", _GROUPS.sub(" ", name)))


def file_year(name: str | None) -> int | None:
    """The year a file is named after: "Hellboy (2019).mkv", "Blade.Runner.2049.2017.1080p.mkv"
    → 2019, 2017 (the one in brackets, else the last one: a title may hold a number)."""
    if not name:
        return None
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    found = _YEAR_IN_PARENS.findall(base) or _YEAR.findall(base)
    return int(found[-1]) if found else None


def file_title(name: str | None) -> str | None:
    """The title a file is named after: "Rogue One - A Star Wars Story (2016) Bluray-2160p.mkv" →
    "rogue one a star wars story"; none without a year to end it (a scene name, a bare title)."""
    if not name:
        return None
    base = _EXTENSION.sub("", name.replace("\\", "/").rsplit("/", 1)[-1])
    base = _GROUPS.sub(" ", base)
    marks = list(_YEAR_IN_PARENS.finditer(base)) or list(_YEAR.finditer(base))
    if not marks:
        return None
    title = normalize_title(base[: marks[-1].start()].replace(".", " ").replace("_", " "))
    return title or None


def alike(a: str, b: str) -> bool:
    return SequenceMatcher(None, a, b).ratio() >= SIMILAR


def runtime_fit(runtime_min: int | None, file_s: int | None) -> str | None:
    """ "fits", "far" or None (in between, or a length unknown)."""
    if not runtime_min or not file_s:
        return None
    gap = abs(file_s / 60 - runtime_min)
    if gap <= max(FIT_MIN, FIT_SHARE * runtime_min):
        return "fits"
    if gap > max(FAR_MIN, FAR_SHARE * runtime_min):
        return "far"
    return None


def verdict_of(reasons: list[str] | tuple[str, ...]) -> str:
    """Radarr/Sonarr are wrong when what the file itself says against them weighs more than what it,
    and the request, say against Plex; Plex otherwise, a tie and no evidence included. A side whose
    TMDB id TMDB no longer knows is wrong, whatever the rest says."""
    if (GONE_MANAGER in reasons) != (GONE_PLEX in reasons):
        return MANAGER_WRONG if GONE_MANAGER in reasons else PLEX_WRONG
    against_manager, against_plex = _weights(reasons)
    return MANAGER_WRONG if against_manager > against_plex else PLEX_WRONG


# How much each piece of evidence weighs in the confidence of a verdict: a vanished id settles it;
# the file's length far from a title, its year or its name say a lot; a fitting length or the
# request a little.
WEIGHTS = {
    GONE_MANAGER: 3,
    GONE_PLEX: 3,
    "runtime_far_manager": 2,
    "runtime_far_plex": 2,
    "file_year_plex": 2,
    "file_year_manager": 2,
    "file_names_plex": 2,
    "file_names_manager": 2,
}


def _weights(reasons: list[str] | tuple[str, ...]) -> tuple[int, int]:
    """The weight of the evidence against Radarr/Sonarr, and against Plex (the folder not counted)."""
    manager = sum(WEIGHTS.get(r, 1) for r in reasons if r in AGAINST_MANAGER or r == GONE_MANAGER)
    plex = sum(WEIGHTS.get(r, 1) for r in reasons if r in AGAINST_PLEX or r == GONE_PLEX)
    return manager, plex


def confidence_of(reasons: list[str] | tuple[str, ...]) -> float:
    """How sure the verdict is, from 0.5 (no evidence, or a tie: Plex by default) toward 1: the
    weight of the evidence for it against the weight against it, smoothed so that one hint is never
    certainty."""
    manager, plex = _weights(reasons)
    support, oppose = (manager, plex) if verdict_of(reasons) == MANAGER_WRONG else (plex, manager)
    return round(max(0.5, (1 + support) / (2 + support + oppose)), 2)


def stored_confidence(judged: object) -> float | None:
    if not isinstance(judged, dict) or not isinstance(judged.get("reasons"), list):
        return None
    return confidence_of([str(r) for r in judged["reasons"]])


def stored_verdict(judged: object) -> str | None:
    """A stored judgement's verdict, weighed again from its reasons (the rule may have changed)."""
    if not isinstance(judged, dict):
        return None
    reasons = judged.get("reasons")
    if isinstance(reasons, list):
        return verdict_of([str(r) for r in reasons])
    return str(judged["verdict"]) if judged.get("verdict") else None


@dataclass(frozen=True)
class Judgement:
    verdict: str
    reasons: tuple[str, ...]
    file_s: int | None = None
    manager_runtime: int | None = None
    plex_runtime: int | None = None
    folder_title: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "reasons": list(self.reasons),
            "file_s": self.file_s,
            "manager_runtime": self.manager_runtime,
            "plex_runtime": self.plex_runtime,
            "folder_title": self.folder_title,
        }


def judge(
    *,
    folder: str,
    manager_title: str,
    plex_title: str | None,
    other_titles: tuple[str, ...] = (),
    file_s: int | None,
    manager_runtime: int | None,
    plex_runtime: int | None = None,
    requested_manager: bool = False,
    file_name: str | None = None,
    manager_year: int | None = None,
    plex_year: int | None = None,
    manager_gone: bool = False,
    plex_gone: bool = False,
    ai_pick: str | None = None,
) -> Judgement:
    """Weigh the evidence of a wrong match. Each reason counts once for one side (verdict_of)."""
    against_manager: list[str] = [GONE_MANAGER] if manager_gone else []
    against_plex: list[str] = [GONE_PLEX] if plex_gone else []
    manager_fit = runtime_fit(manager_runtime, file_s)
    plex_fit = runtime_fit(plex_runtime, file_s)
    if manager_fit == "far":
        against_manager.append("runtime_far_manager")
    if plex_fit == "far":
        against_plex.append("runtime_far_plex")
    if manager_fit == "fits" and plex_fit != "fits":
        against_plex.append("runtime_fits_manager")
    if plex_fit == "fits" and manager_fit != "fits":
        against_manager.append("runtime_fits_plex")
    if manager_fit == plex_fit == "fits" and file_s and manager_runtime and plex_runtime:
        manager_gap = abs(file_s / 60 - manager_runtime)
        plex_gap = abs(file_s / 60 - plex_runtime)
        if plex_gap - manager_gap >= CLOSER_MIN:
            against_plex.append("runtime_closer_manager")
        elif manager_gap - plex_gap >= CLOSER_MIN:
            against_manager.append("runtime_closer_plex")
    named_year = file_year(file_name)
    if named_year and manager_year and plex_year and manager_year != plex_year:
        if named_year == plex_year:  # Radarr's renaming would have put its own year there
            against_manager.append("file_year_plex")
        elif named_year == manager_year:
            against_plex.append("file_year_manager")
    ours = {normalize_title(t) for t in (manager_title, *other_titles)} - {""}
    theirs = normalize_title(plex_title) if plex_title else ""
    named = folder_title(folder)
    # Radarr named the folder after a title of its own (at the time it was added): the file being
    # named alike says nothing against it (Mascarade: folder and file "Masquerade (2022)")
    known = ours | ({named} if named else set())
    in_file = file_title(file_name)
    if in_file and theirs and not any(alike(t, theirs) for t in known):
        if in_file == theirs and in_file not in known:
            against_manager.append("file_names_plex")
        elif in_file in ours and in_file != theirs:
            against_plex.append("file_names_manager")
    if requested_manager:  # the household asked for this very title in Seerr
        against_plex.append("request_names_manager")
    if ai_pick == "plex":
        against_manager.append(AI_PLEX)
    elif ai_pick == "manager":
        against_plex.append(AI_MANAGER)
    by_manager = bool(named) and named in ours
    by_plex = bool(named) and named == theirs
    if by_plex and not by_manager:
        against_manager.append("folder_names_plex")
    if by_manager and not by_plex:
        against_plex.append("folder_names_manager")
    reasons = tuple(against_manager + against_plex)
    return Judgement(
        verdict=verdict_of(reasons),
        reasons=reasons,
        file_s=file_s,
        manager_runtime=manager_runtime,
        plex_runtime=plex_runtime,
        folder_title=named or None,
    )
