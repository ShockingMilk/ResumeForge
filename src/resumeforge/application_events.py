"""Append-only application event history and integrity verification."""

from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from resumeforge.application_models import (
    EVENT_TYPE_PATTERN,
    LOCK_RETRY_SECONDS,
    LOCK_TIMEOUT_SECONDS,
    ApplicationHistoryError,
    _now,
    _sha256_bytes,
)


@contextmanager
def _directory_lock(
    lock_directory: Path,
    *,
    description: str,
) -> Iterator[None]:
    """Acquire a cross-platform lock by exclusively creating a directory."""
    lock_directory.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    acquired = False

    while not acquired:
        try:
            lock_directory.mkdir()
            acquired = True
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise ApplicationHistoryError(
                    f"Timed out waiting for {description} lock: {lock_directory}"
                ) from None

            time.sleep(LOCK_RETRY_SECONDS)
        except OSError as error:
            raise ApplicationHistoryError(
                f"Unable to acquire {description} lock: {error}"
            ) from error

    try:
        yield
    finally:
        try:
            lock_directory.rmdir()
        except OSError:
            pass


def _canonical_json(document: dict[str, Any]) -> bytes:
    """Serialize a mapping consistently for event hashing."""
    return json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _event_hash(event: dict[str, Any]) -> str:
    """Hash an event without including its own hash field."""
    unhashed = {key: value for key, value in event.items() if key != "event_hash"}

    return _sha256_bytes(_canonical_json(unhashed))


def _read_and_verify_events(
    application_directory: Path,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Read an event log and validate its sequence and hash chain."""
    events_path = application_directory / "events.jsonl"

    if not events_path.is_file():
        return [], []

    events: list[dict[str, Any]] = []
    issues: list[str] = []
    previous_hash: str | None = None

    try:
        lines = events_path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        return [], [f"Could not read event log: {error}"]

    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            issues.append(f"Event log contains an empty line at line {line_number}.")
            continue

        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            issues.append(f"Event log contains invalid JSON at line {line_number}.")
            continue

        if not isinstance(event, dict):
            issues.append(f"Event at line {line_number} is not a JSON object.")
            continue

        events.append(event)
        expected_sequence = len(events)

        if event.get("sequence") != expected_sequence:
            issues.append(f"Event sequence is invalid at line {line_number}.")

        if event.get("previous_event_hash") != previous_hash:
            issues.append(f"Previous event hash is invalid at line {line_number}.")

        stored_hash = event.get("event_hash")
        calculated_hash = _event_hash(event)

        if stored_hash != calculated_hash:
            issues.append(f"Event hash is invalid at line {line_number}.")

        previous_hash = stored_hash if isinstance(stored_hash, str) else calculated_hash

    return events, issues


def _append_event(
    application_directory: Path,
    event_type: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Append one hash-linked event without rewriting existing entries."""
    if not isinstance(event_type, str) or not EVENT_TYPE_PATTERN.fullmatch(event_type):
        raise ApplicationHistoryError("Invalid event type.")

    events_path = application_directory / "events.jsonl"
    lock_directory = application_directory / ".events.lock"

    with _directory_lock(
        lock_directory,
        description="application event",
    ):
        events, issues = _read_and_verify_events(application_directory)

        if issues:
            raise ApplicationHistoryError(
                "Cannot append to an invalid event log: " + "; ".join(issues)
            )

        previous_hash = events[-1].get("event_hash") if events else None

        event = {
            "event_id": f"EVT-{uuid.uuid4().hex[:12]}",
            "sequence": len(events) + 1,
            "timestamp": _now(),
            "event_type": event_type,
            "payload": payload,
            "previous_event_hash": previous_hash,
        }
        event["event_hash"] = _event_hash(event)

        try:
            with events_path.open(
                "a",
                encoding="utf-8",
                newline="\n",
            ) as handle:
                handle.write(
                    json.dumps(
                        event,
                        sort_keys=True,
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as error:
            raise ApplicationHistoryError(f"Unable to append application event: {error}") from error

    return event
