import json
from pathlib import Path

import pytest
import yaml

from resumeforge.application_history import (
    ApplicationHistoryError,
    add_application_event,
    capture_application,
    create_application,
    load_application,
    update_application_status,
    verify_application,
)
from resumeforge.cli import run_init
from resumeforge.resume_generation import generate_resume


def prepare_workspace(tmp_path: Path) -> Path:
    run_init(tmp_path)

    posting_directory = tmp_path / "job-postings" / "incoming" / "systems-admin-12345678"
    posting_directory.mkdir(parents=True)
    (posting_directory / "source.txt").write_text(
        "Synthetic Systems Administrator posting.",
        encoding="utf-8",
    )
    (posting_directory / "extracted.txt").write_text(
        "Synthetic Systems Administrator posting.",
        encoding="utf-8",
    )
    (posting_directory / "posting.yaml").write_text(
        yaml.safe_dump(
            {
                "job_id": "systems-admin-12345678",
                "title": "Systems Administrator",
                "company": "Example Systems",
                "location": "Remote",
                "url": "https://example.invalid/jobs/123",
                "source_file": "source.txt",
                "extracted_text_file": "extracted.txt",
                "source_sha256": "synthetic-hash",
                "imported_at": "2026-01-01T12:00:00+00:00",
                "analysis_status": "not_analyzed",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    return tmp_path


def add_synthetic_selection(root: Path) -> None:
    record_directory = root / "data" / "career" / "employment"
    record_directory.mkdir(parents=True, exist_ok=True)
    (record_directory / "emp-001.yaml").write_text(
        yaml.safe_dump(
            {
                "record_id": "EMP-001",
                "schema_version": "1.0",
                "employer": "Example Employer",
                "job_title": "IT Specialist",
                "privacy": "shareable",
                "verification_status": "user_confirmed",
                "description": "Synthetic career record.",
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    selection_directory = root / "job-postings" / "selections"
    selection_directory.mkdir(parents=True, exist_ok=True)
    (selection_directory / "systems-admin-12345678.yaml").write_text(
        yaml.safe_dump(
            {
                "job_id": "systems-admin-12345678",
                "status": "approved",
                "match_report_reviewed": True,
                "records": [
                    {
                        "record_id": "EMP-001",
                        "record_type": "employment",
                        "decision": "include",
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )


def create_test_application(root: Path) -> dict:
    return create_application(root, "systems-admin-12345678")


def generate_and_capture_after_record_change(root: Path) -> dict:
    """Generate a resume, change a source record, and capture an application."""
    job_id = "systems-admin-12345678"
    record_path = root / "data" / "career" / "employment" / "emp-001.yaml"

    add_synthetic_selection(root)
    original_record = record_path.read_bytes()

    application = create_test_application(root)

    generate_resume(root, job_id)

    changed_record = yaml.safe_load(record_path.read_text(encoding="utf-8"))
    changed_record["description"] = "Changed after resume generation."
    record_path.write_text(
        yaml.safe_dump(changed_record, sort_keys=False),
        encoding="utf-8",
    )

    snapshot = capture_application(
        root,
        application["application_id"],
        note="Regression test: source changed after generation.",
    )

    generation_manifest_path = root / "output" / "resumes" / job_id / "manifest.yaml"
    generation_manifest = yaml.safe_load(generation_manifest_path.read_text(encoding="utf-8"))

    bundle_reference = generation_manifest["generation_bundle"]
    bundle_directory = Path(bundle_reference["directory"])
    if bundle_directory.is_absolute():
        bundle_directory = bundle_directory.relative_to(root)

    bundle_manifest = yaml.safe_load(
        (root / bundle_directory / "manifest.yaml").read_text(encoding="utf-8")
    )

    record_input = next(
        item
        for item in bundle_manifest["inputs"]
        if item["source_path"].endswith("data/career/employment/emp-001.yaml")
    )

    snapshot_directory = (
        root
        / "applications"
        / application["application_id"]
        / "snapshots"
        / snapshot["snapshot_id"]
    )
    archived_record = snapshot_directory / "workspace" / bundle_directory / record_input["path"]

    return {
        "application": application,
        "snapshot": snapshot,
        "original_record": original_record,
        "live_record": record_path,
        "archived_record": archived_record,
    }


def test_create_application_creates_metadata_and_event_log(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)

    application = create_test_application(root)

    assert application["application_id"].startswith("APP-")
    assert application["job_id"] == "systems-admin-12345678"
    assert application["status"] == "draft"
    assert application["company"] == "Example Systems"

    application_directory = root / "applications" / application["application_id"]
    assert (application_directory / "application.yaml").is_file()
    assert (application_directory / "events.jsonl").is_file()

    report = verify_application(root, application["application_id"])
    assert report["ok"] is True
    assert report["event_count"] == 1
    assert report["snapshot_count"] == 0


def test_application_ids_are_unique_for_multiple_applications(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)

    first = create_test_application(root)
    second = create_test_application(root)

    assert first["application_id"] != second["application_id"]


def test_application_rejects_invalid_job_id(tmp_path: Path) -> None:
    root = prepare_workspace(tmp_path)

    with pytest.raises(ApplicationHistoryError, match="Invalid job ID"):
        create_application(root, "../outside")


def test_status_change_updates_metadata_and_event_history(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)

    update_application_status(
        root,
        application["application_id"],
        "submitted",
        note="Synthetic submission event.",
    )

    updated = load_application(root, application["application_id"])
    assert updated["status"] == "submitted"

    report = verify_application(root, application["application_id"])
    assert report["ok"] is True
    assert report["event_count"] == 2


def test_application_event_is_appended_without_rewriting_history(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)
    events_path = root / "applications" / application["application_id"] / "events.jsonl"

    original_lines = events_path.read_text(encoding="utf-8").splitlines()

    add_application_event(
        root,
        application["application_id"],
        event_type="interview",
        occurred_on="2026-12-10",
        note="Synthetic first-round interview.",
    )

    updated_lines = events_path.read_text(encoding="utf-8").splitlines()

    assert updated_lines[:-1] == original_lines
    assert len(updated_lines) == len(original_lines) + 1

    interview_event = json.loads(updated_lines[-1])
    assert interview_event["event_type"] == "interview"
    assert interview_event["payload"]["occurred_on"] == "2026-12-10"


def test_application_event_rejects_invalid_date(tmp_path: Path) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)

    with pytest.raises(ApplicationHistoryError, match="YYYY-MM-DD"):
        add_application_event(
            root,
            application["application_id"],
            event_type="interview",
            occurred_on="December 10",
        )


def test_capture_preserves_posting_and_selected_career_record(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    add_synthetic_selection(root)
    application = create_test_application(root)

    snapshot = capture_application(root, application["application_id"])

    snapshot_root = (
        root
        / "applications"
        / application["application_id"]
        / "snapshots"
        / snapshot["snapshot_id"]
    )

    preserved_posting = (
        snapshot_root
        / "workspace"
        / "job-postings"
        / "incoming"
        / "systems-admin-12345678"
        / "source.txt"
    )
    preserved_record = (
        snapshot_root / "workspace" / "data" / "career" / "employment" / "emp-001.yaml"
    )

    assert preserved_posting.read_text(encoding="utf-8") == (
        "Synthetic Systems Administrator posting."
    )
    assert "EMP-001" in preserved_record.read_text(encoding="utf-8")
    assert snapshot["file_count"] >= 5

    report = verify_application(root, application["application_id"])
    assert report["ok"] is True
    assert report["snapshot_count"] == 1
    assert report["verified_snapshot_count"] == 1


def test_each_capture_creates_a_new_snapshot(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)

    first = capture_application(root, application["application_id"])
    second = capture_application(root, application["application_id"])

    assert first["snapshot_id"] != second["snapshot_id"]

    updated = load_application(root, application["application_id"])
    assert len(updated["snapshots"]) == 2
    assert updated["latest_snapshot_id"] == second["snapshot_id"]


def test_snapshot_tampering_is_detected(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)
    snapshot = capture_application(root, application["application_id"])

    preserved_source = (
        root
        / "applications"
        / application["application_id"]
        / "snapshots"
        / snapshot["snapshot_id"]
        / "workspace"
        / "job-postings"
        / "incoming"
        / "systems-admin-12345678"
        / "source.txt"
    )
    preserved_source.write_text("Modified after capture.", encoding="utf-8")

    report = verify_application(root, application["application_id"])

    assert report["ok"] is False
    assert any("hash mismatch" in issue for issue in report["issues"])


def test_event_log_tampering_is_detected(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    application = create_test_application(root)
    events_path = root / "applications" / application["application_id"] / "events.jsonl"

    event = json.loads(events_path.read_text(encoding="utf-8"))
    event["payload"]["job_id"] = "changed-job-id"
    events_path.write_text(
        json.dumps(event, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    report = verify_application(root, application["application_id"])

    assert report["ok"] is False
    assert any("Event hash is invalid" in issue for issue in report["issues"])


def test_restricted_selected_record_is_not_snapshotted(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)
    add_synthetic_selection(root)
    record_path = root / "data" / "career" / "employment" / "emp-001.yaml"
    record = yaml.safe_load(record_path.read_text(encoding="utf-8"))
    record["privacy"] = "restricted"
    record_path.write_text(
        yaml.safe_dump(record, sort_keys=False),
        encoding="utf-8",
    )

    application = create_test_application(root)

    with pytest.raises(ApplicationHistoryError, match="restricted"):
        capture_application(root, application["application_id"])


def test_generation_bundle_preserves_original_record_before_snapshot_capture(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)

    result = generate_and_capture_after_record_change(root)

    assert result["live_record"].read_bytes() != result["original_record"]
    assert result["archived_record"].is_file()
    assert result["archived_record"].read_bytes() == result["original_record"]

    report = verify_application(
        root,
        result["application"]["application_id"],
    )

    assert report["ok"] is True
    assert report["snapshot_count"] == 1
    assert report["verified_snapshot_count"] == 1


def test_generation_bundle_tampering_is_detected(
    tmp_path: Path,
) -> None:
    root = prepare_workspace(tmp_path)

    result = generate_and_capture_after_record_change(root)

    archived_record = result["archived_record"]
    archived_record.write_bytes(archived_record.read_bytes() + b"\n# Tampered after capture\n")

    report = verify_application(
        root,
        result["application"]["application_id"],
    )

    assert report["ok"] is False
    assert any("hash mismatch" in issue.lower() for issue in report["issues"])
