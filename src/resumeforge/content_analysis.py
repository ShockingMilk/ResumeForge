"""Relevance, redundancy, and requirement-coverage analysis."""

from __future__ import annotations

from typing import Any

from resumeforge.content_ranking import tokens


def _similarity(left: str, right: str) -> float:
    left_tokens = tokens(left)
    right_tokens = tokens(right)

    if not left_tokens or not right_tokens:
        return 0.0

    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def analyze_content(
    ranked_items: list[dict[str, Any]],
    requirements: list[dict[str, Any]],
) -> dict[str, Any]:
    """Identify review flags without automatically removing content.

    Missing candidate content is described as an observation, never as proof
    that the user lacks a qualification.
    """
    flags_by_item: dict[str, list[dict[str, Any]]] = {item["item_id"]: [] for item in ranked_items}
    redundancy_pairs: list[dict[str, Any]] = []

    for item in ranked_items:
        item_flags = flags_by_item[item["item_id"]]

        if item["relevance_score"] == 0:
            item_flags.append(
                {
                    "code": "no_requirement_overlap",
                    "severity": "info",
                    "message": (
                        "No direct requirement overlap was identified. "
                        "Review whether this content adds useful context."
                    ),
                }
            )
        elif item["relevance_score"] < 15:
            item_flags.append(
                {
                    "code": "low_relevance",
                    "severity": "info",
                    "message": "The detected requirement overlap is limited.",
                }
            )

        if item.get("verification_status") == "unverified":
            item_flags.append(
                {
                    "code": "unverified_source_record",
                    "severity": "warning",
                    "message": (
                        "The source career record is unverified. Ranking does "
                        "not change its verification status."
                    ),
                }
            )

    for index, left in enumerate(ranked_items):
        for right in ranked_items[index + 1 :]:
            similarity = _similarity(
                left["original_text"],
                right["original_text"],
            )

            if similarity >= 0.85:
                pair = {
                    "left_item_id": left["item_id"],
                    "right_item_id": right["item_id"],
                    "similarity": round(similarity, 3),
                    "message": (
                        "These items contain highly similar wording. "
                        "Review them for duplication; neither is removed automatically."
                    ),
                }
                redundancy_pairs.append(pair)

                flags_by_item[left["item_id"]].append(
                    {
                        "code": "possible_redundancy",
                        "severity": "info",
                        "related_item_id": right["item_id"],
                        "message": pair["message"],
                    }
                )
                flags_by_item[right["item_id"]].append(
                    {
                        "code": "possible_redundancy",
                        "severity": "info",
                        "related_item_id": left["item_id"],
                        "message": pair["message"],
                    }
                )

    requirement_coverage = []

    for requirement in requirements:
        supporting = [
            item["item_id"]
            for item in ranked_items
            if requirement["requirement_id"] in item["matched_requirement_ids"]
        ]

        requirement_coverage.append(
            {
                "requirement_id": requirement["requirement_id"],
                "requirement_text": requirement["text"],
                "classification": requirement.get("classification"),
                "priority": requirement.get("priority"),
                "candidate_item_ids": supporting,
                "candidate_count": len(supporting),
                "coverage_status": (
                    "candidate_content_identified"
                    if supporting
                    else "no_candidate_content_identified"
                ),
                "interpretation": (
                    "Potential supporting content was identified for review."
                    if supporting
                    else (
                        "No candidate content was identified in the selected "
                        "career records. This is not a confirmed qualification gap."
                    )
                ),
            }
        )

    return {
        "item_flags": flags_by_item,
        "redundancy_pairs": redundancy_pairs,
        "requirement_coverage": requirement_coverage,
        "summary": {
            "content_item_count": len(ranked_items),
            "flagged_item_count": sum(bool(flags) for flags in flags_by_item.values()),
            "possible_redundancy_count": len(redundancy_pairs),
            "requirements_with_candidates": sum(
                item["candidate_count"] > 0 for item in requirement_coverage
            ),
            "requirements_without_candidates": sum(
                item["candidate_count"] == 0 for item in requirement_coverage
            ),
        },
    }
