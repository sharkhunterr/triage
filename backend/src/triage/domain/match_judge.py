"""Which side of a wrong match is wrong (#38), as a pure function.

A wrong match only says that Radarr/Sonarr and Plex point to different titles. Radarr can be the
one that is wrong (an old match to a short film of the same name, a re-match after the folder was
named). The evidence: the real length of the file against the official runtime of each title, and
the folder name against each title. The verdict is a hint for the owner and a brake on automatic
corrections, never a reason to write to Radarr or Sonarr (Constitution I).
"""

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

MANAGER_WRONG = "manager_wrong"  # Radarr/Sonarr probably hold the wrong title: fix it there
PLEX_WRONG = "plex_wrong"  # the evidence agrees with Radarr/Sonarr: Plex's Fix Match is the fix
UNSURE = "unsure"

FIT_MIN, FIT_SHARE = 12, 0.15  # a runtime within 12 min or 15 % of the file fits
FAR_MIN, FAR_SHARE = 20, 0.30  # beyond 20 min and 30 % it is another title
CLOSER_MIN = 6  # both fit, but one is closer to the file by at least this many minutes

_GROUPS = re.compile(r"\{[^}]*\}|\[[^\]]*\]")  # {tmdb-…}, [1080p] …
_YEAR_TAIL = re.compile(r"\s*\((?:19|20)\d{2}\).*$")


def normalize_title(value: str) -> str:
    """Casefolded, without accents or punctuation; articles kept ("La …" is not "Une …")."""
    text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    text = text.casefold().replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def folder_title(folder: str) -> str:
    """The title a folder is named after: "La Proposition (2009) {tmdb-18240}" → "la proposition"."""
    name = folder.rstrip("/").rsplit("/", 1)[-1]
    return normalize_title(_YEAR_TAIL.sub("", _GROUPS.sub(" ", name)))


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
    file_s: int | None,
    manager_runtime: int | None,
    plex_runtime: int | None = None,
    requested_manager: bool = False,
) -> Judgement:
    """Weigh the evidence of a wrong match. Each reason counts once for one side; the side with
    more evidence against it is the wrong one, a tie is unsure."""
    against_manager: list[str] = []
    against_plex: list[str] = []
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
    if requested_manager:  # the household asked for this very title in Seerr
        against_plex.append("request_names_manager")
    named = folder_title(folder)
    by_manager = bool(named) and named == normalize_title(manager_title)
    by_plex = bool(named) and plex_title is not None and named == normalize_title(plex_title)
    if by_plex and not by_manager:
        against_manager.append("folder_names_plex")
    if by_manager and not by_plex:
        against_plex.append("folder_names_manager")
    if len(against_manager) > len(against_plex):
        verdict = MANAGER_WRONG
    elif len(against_plex) > len(against_manager):
        verdict = PLEX_WRONG
    else:
        verdict = UNSURE
    return Judgement(
        verdict=verdict,
        reasons=tuple(against_manager + against_plex),
        file_s=file_s,
        manager_runtime=manager_runtime,
        plex_runtime=plex_runtime,
        folder_title=named or None,
    )
