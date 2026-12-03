"""Conservative, deterministic wording suggestions for career content."""

from __future__ import annotations

import re
from typing import Any


class ContentRefinementError(Exception):
    """Raised when a proposed refinement cannot be validated."""


# These prefixes are grammatical framing rather than factual claims.
# The transformation deliberately does not add verbs, outcomes, metrics,
# technologies, responsibilities, or qualifications.
SAFE_PREFIXES = (
    re.compile(r"^my responsibilities included\s+", re.IGNORECASE),
    re.compile(r"^i was responsible for\s+", re.IGNORECASE),
    re.compile(r"^i am responsible for\s+", re.IGNORECASE),
    re.compile(r"^responsible for\s+", re.IGNORECASE),
    re.compile(r"^i\s+", re.IGNORECASE),
)

NUMBER_PATTERN = re.compile(r"\b\d+(?:[.,]\d+)?%?\b")
ACRONYM_PATTERN = re.compile(r"\b[A-Z][A-Z0-9+#./-]{1,}\b")


def _normalize_whitespace(value: str) -> str:
    """Normalize whitespace without changing the words."""
    return re.sub(r"\s+", " ", value).strip()


def factual_anchors(value: str) -> set[str]:
    """Return numeric values and uppercase technical terms worth preserving."""
    return set(NUMBER_PATTERN.findall(value)) | set(ACRONYM_PATTERN.findall(value))


def validate_factual_anchors(original: str, proposed: str) -> None:
    """Reject a proposal that drops numeric or uppercase factual anchors."""
    if not isinstance(original, str) or not isinstance(proposed, str):
        raise ContentRefinementError("Original and proposed content must be text.")

    if not proposed.strip():
        raise ContentRefinementError("Proposed content cannot be empty.")

    missing = factual_anchors(original) - factual_anchors(proposed)

    if missing:
        raise ContentRefinementError(
            "The proposed wording omits protected factual anchors: " + ", ".join(sorted(missing))
        )


def suggest_refinement(value: str) -> dict[str, Any]:
    """Suggest only safe whitespace or grammatical-prefix cleanup.

    The original wording is always retained. A suggestion is never applied
    automatically and must be explicitly approved by the user.
    """
    if not isinstance(value, str) or not value.strip():
        raise ContentRefinementError("Content to refine must be non-empty text.")

    original = value
    candidate = _normalize_whitespace(value)

    suggestion_type = "whitespace_cleanup"
    reason = "Normalize spacing without changing the wording."

    for pattern in SAFE_PREFIXES:
        stripped = pattern.sub("", candidate, count=1)

        if stripped != candidate and stripped.strip():
            candidate = stripped.strip()
            candidate = candidate[0].upper() + candidate[1:]
            suggestion_type = "grammatical_prefix_cleanup"
            reason = (
                "Remove a first-person or responsibility-introduction "
                "phrase while retaining the underlying statement."
            )
            break

    if candidate == original:
        candidate = _normalize_whitespace(original)

    validate_factual_anchors(original, candidate)

    return {
        "original_text": original,
        "suggested_text": candidate if candidate != original else None,
        "suggestion_type": suggestion_type if candidate != original else None,
        "reason": reason
        if candidate != original
        else ("No safe wording change was identified. Keep the original text."),
        "factual_anchors": sorted(factual_anchors(original)),
        "anchor_check": "passed",
        "requires_user_approval": True,
    }
