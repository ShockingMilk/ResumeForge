"""Deterministic ranking of individual career-content items."""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path
from typing import Any

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "been",
    "by",
    "for",
    "from",
    "had",
    "has",
    "have",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "our",
    "the",
    "their",
    "this",
    "to",
    "was",
    "were",
    "with",
    "you",
    "your",
    "experience",
    "experienced",
    "ability",
    "knowledge",
    "skills",
    "skill",
    "years",
    "year",
    "required",
    "preferred",
}

PRIORITY_WEIGHTS = {
    "high": 1.25,
    "medium": 1.0,
    "low": 0.75,
}

CONTENT_FIELDS = {
    "employment": {
        "description": "scalar",
        "responsibilities": "list",
    },
    "achievement": {
        "summary": "scalar",
        "outcomes": "list",
    },
    "education": {
        "credential": "scalar",
        "description": "scalar",
    },
    "certification": {
        "name": "scalar",
    },
    "skill": {
        "name": "scalar",
    },
    "project": {
        "summary": "scalar",
        "technologies": "list",
        "outcomes": "list",
    },
    "volunteer": {
        "description": "scalar",
        "responsibilities": "list",
    },
}


def normalize_text(value: str) -> str:
    """Normalize text for deterministic comparison."""
    value = value.casefold()
    value = re.sub(r"[^a-z0-9+#./-]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def tokens(value: str) -> set[str]:
    """Return meaningful comparison tokens."""
    return {
        token
        for token in normalize_text(value).split()
        if token not in STOPWORDS and len(token) > 1
    }


def extract_content_items(
    selected_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Create stable, traceable content items from approved career records."""
    items: list[dict[str, Any]] = []

    for selected in selected_records:
        record_type = selected["record_type"]
        record = selected["record"]
        record_id = selected["record_id"]
        source_path = Path(selected["path"])
        source_hash = sha256(source_path.read_bytes()).hexdigest()

        for field, field_kind in CONTENT_FIELDS.get(record_type, {}).items():
            value = record.get(field)

            if field_kind == "scalar":
                if isinstance(value, str) and value.strip():
                    items.append(
                        {
                            "item_id": f"{record_id}:{field}",
                            "record_id": record_id,
                            "record_type": record_type,
                            "field": field,
                            "index": None,
                            "original_text": value,
                            "source_record_sha256": source_hash,
                            "verification_status": selected["verification_status"],
                        }
                    )

            elif field_kind == "list" and isinstance(value, list):
                for index, entry in enumerate(value):
                    if isinstance(entry, str) and entry.strip():
                        items.append(
                            {
                                "item_id": f"{record_id}:{field}:{index:03d}",
                                "record_id": record_id,
                                "record_type": record_type,
                                "field": field,
                                "index": index,
                                "original_text": entry,
                                "source_record_sha256": source_hash,
                                "verification_status": selected["verification_status"],
                            }
                        )

    return items


def rank_content_items(
    items: list[dict[str, Any]],
    requirements: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Rank content without conflating relevance, priority, or verification.

    `relevance_score` measures textual relevance.
    `priority_weighted_score` adjusts ordering emphasis using the user's
    separately reviewed high/medium/low priority plan.
    Neither score establishes truth or verification.
    """
    ranked: list[dict[str, Any]] = []

    for source_item in items:
        item = dict(source_item)
        item_tokens = tokens(item["original_text"])
        requirement_matches: list[dict[str, Any]] = []

        for requirement in requirements:
            requirement_tokens = tokens(requirement.get("text", ""))

            if not requirement_tokens or not item_tokens:
                continue

            matched_terms = sorted(item_tokens & requirement_tokens)
            tag_values = requirement.get("skill_tags", [])
            matched_tags = []

            if isinstance(tag_values, list):
                normalized_item = f" {normalize_text(item['original_text'])} "

                for tag in tag_values:
                    if not isinstance(tag, str):
                        continue

                    phrase = normalize_text(tag.replace("_", " "))
                    if phrase and f" {phrase} " in normalized_item:
                        matched_tags.append(tag)

            term_ratio = len(matched_terms) / len(requirement_tokens)
            tag_ratio = (
                len(matched_tags) / len(tag_values)
                if isinstance(tag_values, list) and tag_values
                else 0.0
            )

            relevance = round(min(100.0, term_ratio * 70 + tag_ratio * 30), 1)
            if relevance <= 0:
                continue

            priority = requirement.get("priority", "medium")
            weight = PRIORITY_WEIGHTS.get(priority, 1.0)

            requirement_matches.append(
                {
                    "requirement_id": requirement["requirement_id"],
                    "requirement_text": requirement["text"],
                    "classification": requirement.get("classification"),
                    "priority": priority,
                    "relevance_score": relevance,
                    "priority_weighted_score": round(relevance * weight, 1),
                    "matched_terms": matched_terms,
                    "matched_tags": sorted(set(matched_tags)),
                }
            )

        requirement_matches.sort(
            key=lambda match: (
                match["priority_weighted_score"],
                match["relevance_score"],
                match["requirement_id"],
            ),
            reverse=True,
        )

        best = requirement_matches[0] if requirement_matches else None

        item.update(
            {
                "matched_requirements": requirement_matches,
                "matched_requirement_ids": [
                    match["requirement_id"] for match in requirement_matches
                ],
                "relevance_score": best["relevance_score"] if best else 0.0,
                "priority_weighted_score": (best["priority_weighted_score"] if best else 0.0),
                "ranking_reasons": (
                    ["Relevant terms: " + ", ".join(best["matched_terms"])]
                    if best and best["matched_terms"]
                    else []
                ),
            }
        )

        if best and best["matched_tags"]:
            item["ranking_reasons"].append(
                "Matching skill tags: " + ", ".join(best["matched_tags"])
            )

        if not requirement_matches:
            item["ranking_reasons"].append(
                "No direct requirement overlap was identified by deterministic matching."
            )

        ranked.append(item)

    ranked.sort(
        key=lambda item: (
            item["priority_weighted_score"],
            item["relevance_score"],
            item["item_id"],
        ),
        reverse=True,
    )

    for rank, item in enumerate(ranked, start=1):
        item["rank"] = rank

    return ranked
