"""Path mappings between the folders Plex sees and those Radarr/Sonarr see (research R5).

Pure functions. Paths compare as normalised POSIX strings, case-sensitive, without a trailing
slash; a prefix only matches whole folder names (``/movies`` never matches ``/movies2``). When
several mappings match, the longest prefix wins; with none, a path is kept as is.
"""

import posixpath
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Mapping:
    plex_prefix: str
    manager_prefix: str

    def as_dict(self) -> dict[str, str]:
        return {"plex_prefix": self.plex_prefix, "manager_prefix": self.manager_prefix}


def normalize(path: str) -> str:
    """``/movies//Dune/`` → ``/movies/Dune``; ``..`` and ``.`` resolved; Windows separators made
    forward slashes. Empty stays empty."""
    path = path.strip().replace("\\", "/")
    if not path:
        return ""
    clean = posixpath.normpath(path)
    return "/" if clean == "//" else clean


def is_under(path: str, prefix: str) -> bool:
    """``path`` is ``prefix`` or a folder below it (both normalised)."""
    if prefix == "/":
        return path.startswith("/")
    return path == prefix or path.startswith(prefix + "/")


def _swap(path: str, source: str, target: str) -> str:
    rest = path[len(source) :] if source != "/" else path[1:]
    rest = rest.lstrip("/")
    return normalize(f"{target}/{rest}") if rest else target


def translate(
    path: str, mappings: Iterable[Mapping], *, to: Literal["plex", "manager"]
) -> tuple[str, Mapping | None]:
    """The path on the other side, and the mapping used (``None``: kept as is)."""
    clean = normalize(path)
    best: tuple[int, Mapping, str, str] | None = None
    for mapping in mappings:
        plex, manager = normalize(mapping.plex_prefix), normalize(mapping.manager_prefix)
        source, target = (manager, plex) if to == "plex" else (plex, manager)
        if source and is_under(clean, source) and (best is None or len(source) > best[0]):
            best = (len(source), mapping, source, target)
    if best is None:
        return clean, None
    _, mapping, source, target = best
    return _swap(clean, source, target), mapping


def to_plex(path: str, mappings: Iterable[Mapping]) -> str:
    return translate(path, mappings, to="plex")[0]


def to_manager(path: str, mappings: Iterable[Mapping]) -> str:
    return translate(path, mappings, to="manager")[0]
