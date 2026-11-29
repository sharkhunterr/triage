"""Every job, step and outcome the worker reports has its words on the activity page, in English and
French (Constitution IX): a missing one shows as a raw key such as ``activity.queue.match_check``."""

import json
import re
from pathlib import Path

import pytest

from triage.domain import match_check as mc
from triage.worker import jobs, match_fix, stop

SRC = Path(__file__).resolve().parents[2] / "src" / "triage"
I18N = Path(__file__).resolve().parents[3] / "frontend" / "src" / "i18n"
LANGUAGES = ("en", "fr")


def _messages(language: str) -> dict[str, str]:
    return json.loads((I18N / f"{language}.json").read_text())


def _reported(pattern: str) -> set[str]:
    return {m for path in SRC.rglob("*.py") for m in re.findall(pattern, path.read_text())}


def _expected_keys() -> set[str]:
    kinds = set(jobs.HANDLERS)
    keys = {f"work.{kind}" for kind in kinds}
    keys |= {f"activity.queue.{stop.group_of(kind)}" for kind in kinds if stop.group_of(kind) != "scan"}
    keys |= {f"activity.step.{name}" for name in _reported(r"\b(?:step|skip)\(\"([a-z_]+)\"")}
    keys |= {f"activity.outcome.{name}" for name in _reported(r"note\(outcome=\"([a-z_]+)\"")}
    outcomes = {
        mc.CORRECT, mc.WRONG_MATCH, mc.UNMATCHED, mc.NOT_IN_PLEX, mc.FOLDER_NOT_FOUND,
        mc.MERGED, mc.SPLIT, mc.CANNOT_VERIFY, mc.WAITING,
    }  # fmt: skip
    keys |= {f"activity.outcome.{outcome}" for outcome in outcomes}
    corrections = {match_fix.APPLIED, match_fix.FAILED, match_fix.UNDONE, match_fix.UNDO_FAILED, "skipped"}
    keys |= {f"activity.outcome.{state}" for state in corrections}
    return keys


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_reported_job_step_and_outcome_has_a_label(language: str) -> None:
    missing = sorted(_expected_keys() - set(_messages(language)))
    assert missing == []
