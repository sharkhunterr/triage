"""The Plex match check (feature 002): one comparison per movie or series, the corrections made
in Plex, and the owner-started scans (data-model.md). Radarr, Sonarr and Plex stay the source of
truth (Constitution V): Triage keeps only what it checked and what it changed."""

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from triage.models.base import Base


class MatchScan(Base):
    """An owner-started check of one Radarr or Sonarr root folder: proposals only."""

    __tablename__ = "match_scan"

    id: Mapped[int] = mapped_column(primary_key=True)
    manager: Mapped[str] = mapped_column(String(8))  # radarr | sonarr
    root_folder_path: Mapped[str] = mapped_column(String(500))
    state: Mapped[str] = mapped_column(String(16), default="running")  # running | done | cancelled
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    counts: Mapped[dict[str, Any]]  # per outcome, filled at the end
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None]


class MatchCheck(Base):
    """One comparison of one movie (Radarr) or series (Sonarr) with the Plex item(s) holding its
    folder. The current check of an item is the latest one not superseded."""

    __tablename__ = "match_check"
    __table_args__ = (Index("ix_match_check_kind_manager_id", "kind", "manager_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))  # movie | series
    manager_id: Mapped[int]  # Radarr movie id or Sonarr series id
    manager_title: Mapped[str] = mapped_column(String(300))
    manager_year: Mapped[int | None]
    manager_ids: Mapped[dict[str, Any]]  # {tmdb, imdb, tvdb}
    manager_folder: Mapped[str] = mapped_column(String(500))  # as Radarr / Sonarr report it
    request: Mapped[dict[str, Any] | None]  # {tmdb_id, title, requested_by}
    plex_items: Mapped[list[Any]]  # [{rating_key, library_id, title, year, guid, ids, folders}]
    outcome: Mapped[str] = mapped_column(String(20), index=True)
    request_mismatch: Mapped[bool] = mapped_column(Boolean, default=False)
    facts: Mapped[dict[str, Any]]  # ids and titles at each step, mapped folder, mapping used
    trigger: Mapped[str] = mapped_column(String(10))  # import | scan | recheck | after_fix
    scan_id: Mapped[int | None] = mapped_column(ForeignKey("match_scan.id"))
    state: Mapped[str] = mapped_column(String(8), index=True)  # open | fixed | closed | ignored
    auto_fix_blocked: Mapped[bool] = mapped_column(Boolean, default=False)
    checked_at: Mapped[datetime]
    superseded_by: Mapped[int | None] = mapped_column(ForeignKey("match_check.id"))


class PlexCorrection(Base):
    """A change of one Plex item's match, with what it was before so it can be undone."""

    __tablename__ = "plex_correction"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_check_id: Mapped[int] = mapped_column(ForeignKey("match_check.id"), index=True)
    rating_key: Mapped[str] = mapped_column(String(32))
    previous_guid: Mapped[str] = mapped_column(String(300))
    previous_title: Mapped[str] = mapped_column(String(300))
    previous_year: Mapped[int | None]
    target_ids: Mapped[dict[str, Any]]
    new_guid: Mapped[str | None] = mapped_column(String(300))
    new_title: Mapped[str | None] = mapped_column(String(300))
    new_year: Mapped[int | None]
    actor: Mapped[str] = mapped_column(String(8))  # owner | triage
    # match: the item's match changed; split: an item that merged two titles split apart (#43)
    action: Mapped[str] = mapped_column(String(8), default="match", server_default="match")
    split_keys: Mapped[list[Any] | None] = mapped_column(default=None)  # the parts a split made
    poster_keys: Mapped[dict[str, Any] | None] = mapped_column(default=None)  # a poster's, before/after
    state: Mapped[str] = mapped_column(String(12))  # applied | failed | undone | undo_failed
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]
    undone_at: Mapped[datetime | None]


class RadarrReplacement(Base):
    """A wrong title replaced in Radarr by the right one, on the same folder with its files kept
    (#49): what it was, so that it can be undone (the reverse replacement)."""

    __tablename__ = "radarr_replacement"

    id: Mapped[int] = mapped_column(primary_key=True)
    match_check_id: Mapped[int] = mapped_column(ForeignKey("match_check.id"), index=True)
    old_movie_id: Mapped[int]
    old_tmdb_id: Mapped[int | None]
    old_title: Mapped[str] = mapped_column(String(300))
    old_year: Mapped[int | None]
    new_movie_id: Mapped[int | None]
    new_tmdb_id: Mapped[int]
    new_title: Mapped[str | None] = mapped_column(String(300))
    new_year: Mapped[int | None]
    folder: Mapped[str] = mapped_column(String(500))
    actor: Mapped[str] = mapped_column(String(8))
    state: Mapped[str] = mapped_column(String(12))  # applied | failed | undone | undo_failed
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime]
    undone_at: Mapped[datetime | None]
