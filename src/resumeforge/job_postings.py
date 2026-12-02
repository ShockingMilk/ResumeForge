from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}

REQUIRED_CUES = (
    "required",
    "must have",
    "must possess",
    "minimum of",
    "at least",
    "requirement",
    "required qualification",
    "you have",
    "we require",
)

PREFERRED_CUES = (
    "preferred",
    "desired",
    "ideally",
    "nice to have",
    "a plus",
    "would be an advantage",
    "highly desirable",
)

CATEGORY_KEYWORDS = {
    "education": (
        "degree",
        "bachelor",
        "master",
        "education",
        "diploma",
    ),
    "certification": (
        "certification",
        "certified",
        "certificate",
        "license",
    ),
    "experience": (
        "experience",
        "years",
        "worked",
        "employment",
    ),
    "technical_skill": (
        "python",
        "linux",
        "windows",
        "network",
        "server",
        "database",
        "cloud",
        "virtualization",
        "powershell",
        "security",
        "troubleshoot",
    ),
    "responsibility": (
        "manage",
        "maintain",
        "support",
        "administer",
        "develop",
        "implement",
        "coordinate",
        "monitor",
    ),
}

SKILL_TAG_KEYWORDS = {
    "windows_server": (
        "windows server",
        "windows server administration",
    ),
    "windows": (
        "windows",
        "microsoft windows",
    ),
    "linux": (
        "linux",
        "linux administration",
    ),
    "networking": (
        "networking",
        "network administration",
        "network infrastructure",
    ),
    "troubleshooting": (
        "troubleshooting",
        "troubleshoot",
        "diagnose",
        "problem resolution",
    ),
    "system_administration": (
        "system administration",
        "systems administration",
        "systems administrator",
        "system administrator",
        "administering",
        "administration",
    ),
    "python": ("python",),
    "powershell": ("powershell",),
    "virtualization": (
        "virtualization",
        "virtual machine",
        "hypervisor",
    ),
    "cloud": (
        "cloud computing",
        "cloud infrastructure",
        "cloud services",
    ),
    "cybersecurity": (
        "cybersecurity",
        "cyber security",
        "information security",
    ),
    "database": (
        "database",
        "sql",
        "database administration",
    ),
}

HEADING_PHRASES = (
    "required qualifications",
    "minimum qualifications",
    "basic qualifications",
    "preferred qualifications",
    "desired qualifications",
    "additional qualifications",
    "requirements",
    "required skills",
    "preferred skills",
    "technical skills",
    "skills",
    "responsibilities",
    "key responsibilities",
    "duties",
    "what you will do",
    "what you'll do",
    "what we are looking for",
    "what we're looking for",
    "what you bring",
    "education",
    "experience",
    "certifications",
    "about the role",
    "about the position",
)


class JobPostingError(Exception):
    """Raised when a job posting operation cannot be completed."""


def find_project_root(start: Path | None = None) -> Path:
    """Find the ResumeForge project root."""
    current = (start or Path.cwd()).resolve()

    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file():
            return candidate

    raise JobPostingError(
        "Could not locate the ResumeForge project root. "
        "Run this command from inside the project directory."
    )


def _slugify(value: str) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    return value.strip("-") or "job-posting"


def _generate_job_id(title: str, source_text: str) -> str:
    digest = hashlib.sha256(
        source_text.encode("utf-8")
    ).hexdigest()[:8]

    return f"{_slugify(title)[:40]}-{digest}"


def _extract_document_text(path: Path) -> str:
    """Extract readable text from a supported document."""
    extension = path.suffix.lower()

    if extension in {".txt", ".md"}:
        return path.read_text(encoding="utf-8-sig")

    if extension == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise JobPostingError(
                "PDF support is not installed. Install the "
                "'documents' optional dependencies."
            ) from exc

        reader = PdfReader(str(path))
        pages = [
            page.extract_text() or ""
            for page in reader.pages
        ]

        return "\n\n".join(pages)

    if extension == ".docx":
        try:
            from docx import Document
        except ImportError as exc:
            raise JobPostingError(
                "DOCX support is not installed. Install the "
                "'documents' optional dependencies."
            ) from exc

        document = Document(path)
        paragraphs = [
            paragraph.text
            for paragraph in document.paragraphs
            if paragraph.text.strip()
        ]

        for table in document.tables:
            for row in table.rows:
                paragraphs.append(
                    " | ".join(cell.text for cell in row.cells)
                )

        return "\n".join(paragraphs)

    raise JobPostingError(
        f"Unsupported document format: {extension}"
    )


def _normalize_heading(value: str) -> str:
    """Normalize a possible section heading."""
    value = value.strip().rstrip(":").strip().lower()
    value = re.sub(r"\s+", " ", value)
    return value


def _is_heading(value: str) -> bool:
    """Determine whether text represents a section heading."""
    normalized = _normalize_heading(value)

    if not normalized or len(normalized) > 100:
        return False

    if re.search(r"[.!?]$", value.strip()):
        return False

    if normalized in HEADING_PHRASES:
        return True

    words = normalized.split()

    if len(words) > 6:
        return False

    heading_patterns = (
        r"^(required|minimum|basic|preferred|desired|additional)"
        r"(\s+\w+){0,4}\s+qualifications?$",

        r"^(required|preferred|desired)"
        r"(\s+\w+){0,3}\s+skills?$",

        r"^(key\s+)?responsibilities$",
        r"^(key\s+)?duties$",
    )

    return any(
        re.fullmatch(pattern, normalized)
        for pattern in heading_patterns
    )


def _split_inline_heading(line: str) -> tuple[str | None, str]:
    """
    Separate an inline section heading from its content.

    Example:
        Required qualifications: Three years of experience.
    """
    if ":" not in line:
        return None, line

    heading, remainder = line.split(":", maxsplit=1)

    if _is_heading(heading):
        return heading.strip(), remainder.strip()

    return None, line


def _is_standalone_heading(line: str) -> bool:
    """Recognize headings on their own line."""
    candidate = line.strip()

    if not candidate:
        return False

    return _is_heading(candidate)


def _classify_section(section: str) -> str:
    """Determine the classification implied by a section heading."""
    section_normalized = section.lower()

    if any(
        cue in section_normalized
        for cue in (
            "required",
            "minimum qualifications",
            "basic qualifications",
            "requirements",
        )
    ):
        return "required"

    if any(
        cue in section_normalized
        for cue in (
            "preferred",
            "desired",
            "additional qualifications",
        )
    ):
        return "preferred"

    return "inferred"


def _classify_requirement(text: str, section: str) -> str:
    """Classify a requirement, prioritizing explicit wording."""
    normalized = text.lower()

    if any(cue in normalized for cue in REQUIRED_CUES):
        return "required"

    if any(cue in normalized for cue in PREFERRED_CUES):
        return "preferred"

    return _classify_section(section)


def _has_classification_conflict(text: str, section: str) -> bool:
    """
    Detect disagreement between explicit requirement wording
    and the classification implied by its source section.
    """
    section_classification = _classify_section(section)

    if section_classification == "inferred":
        return False

    normalized = text.lower()
    explicit_classification = None

    if any(cue in normalized for cue in REQUIRED_CUES):
        explicit_classification = "required"
    elif any(cue in normalized for cue in PREFERRED_CUES):
        explicit_classification = "preferred"

    return (
        explicit_classification is not None
        and explicit_classification != section_classification
    )


def _classify_category(text: str) -> str:
    normalized = text.lower()

    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(keyword in normalized for keyword in keywords):
            return category

    return "other"


def _classify_categories(text: str) -> list[str]:
    """Return all applicable categories, not just the primary one."""
    normalized = text.lower()

    categories = [
        category
        for category, keywords in CATEGORY_KEYWORDS.items()
        if any(keyword in normalized for keyword in keywords)
    ]

    return categories or ["other"]


def _extract_skill_tags(text: str) -> list[str]:
    """Identify technology and skill tags mentioned in a requirement."""
    normalized = text.lower()

    return [
        tag
        for tag, keywords in SKILL_TAG_KEYWORDS.items()
        if any(keyword in normalized for keyword in keywords)
    ]


def _is_requirement_candidate(text: str) -> bool:
    normalized = text.lower()

    keywords = (
        "experience",
        "knowledge",
        "ability",
        "skill",
        "proficiency",
        "degree",
        "certification",
        "certified",
        "license",
        "responsible for",
        "responsibilities",
        "qualification",
        "required",
        "preferred",
        "manage",
        "maintain",
        "support",
        "administer",
        "develop",
        "implement",
        "years",
        "familiarity",
        "understanding",
        "troubleshoot",
        "networking",
    )

    return (
        len(text) >= 15
        and any(keyword in normalized for keyword in keywords)
    )


def _split_requirement_sentences(text: str) -> list[str]:
    """Split a line into likely individual requirement statements."""
    return [
        part.strip(" \t-•")
        for part in re.split(
            r"(?<=[.!?])\s+(?=[A-Z0-9])",
            text,
        )
        if part.strip(" \t-•")
    ]


def extract_requirements(
    source_text: str,
) -> list[dict[str, Any]]:
    """
    Extract likely job requirements using deterministic rules.

    Results are suggestions, not verified qualifications.
    Every extracted requirement must be reviewed by the user.
    """
    requirements: list[dict[str, Any]] = []
    current_section = ""
    seen: set[str] = set()

    for raw_line in source_text.splitlines():
        line = raw_line.strip()

        if not line:
            continue

        cleaned = re.sub(
            r"^[\s\-*•▪◦]+",
            "",
            line,
        ).strip()

        if not cleaned:
            continue

        inline_heading, content = _split_inline_heading(cleaned)

        if inline_heading:
            current_section = inline_heading

        elif _is_standalone_heading(cleaned):
            current_section = cleaned.rstrip(":").strip()
            continue

        if not content:
            continue

        for candidate in _split_requirement_sentences(content):
            normalized = re.sub(
                r"\s+",
                " ",
                candidate,
            ).strip().lower()

            if not _is_requirement_candidate(candidate):
                continue

            if normalized in seen:
                continue

            seen.add(normalized)

            requirement_id = hashlib.sha256(
                normalized.encode("utf-8")
            ).hexdigest()[:10].upper()

            categories = _classify_categories(candidate)

            requirements.append(
                {
                    "requirement_id": f"REQ-{requirement_id}",
                    "text": candidate,
                    "classification": _classify_requirement(
                        candidate,
                        current_section,
                    ),
                    "classification_conflict": (
                        _has_classification_conflict(
                            candidate,
                            current_section,
                        )
                    ),
                    "category": _classify_category(candidate),
                    "categories": categories,
                    "skill_tags": _extract_skill_tags(candidate),
                    "source_section": current_section or None,
                    "review_status": "needs_review",
                    "user_notes": "",
                }
            )

    return requirements


def import_posting(
    project_root: Path,
    *,
    title: str,
    company: str = "",
    location: str = "",
    url: str = "",
    source_file: Path | None = None,
    pasted_text: str | None = None,
) -> dict[str, Any]:
    """Import a job posting and preserve its original source."""
    if source_file is None and pasted_text is None:
        raise JobPostingError(
            "Provide either a source file or pasted text."
        )

    if source_file is not None and pasted_text is not None:
        raise JobPostingError(
            "Provide a source file or pasted text, not both."
        )

    if source_file is not None:
        source_file = source_file.expanduser().resolve()

        if not source_file.is_file():
            raise JobPostingError(
                f"Source file does not exist: {source_file}"
            )

        extension = source_file.suffix.lower()

        if extension not in SUPPORTED_EXTENSIONS:
            raise JobPostingError(
                f"Unsupported file type: {extension}. "
                f"Supported types: "
                f"{', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            )

        source_text = _extract_document_text(source_file)
        source_name = f"source{extension}"

    else:
        source_text = pasted_text or ""
        extension = ".txt"
        source_name = "source.txt"

    if not source_text.strip():
        raise JobPostingError(
            "The job posting contains no extractable text."
        )

    job_id = _generate_job_id(title, source_text)

    incoming_directory = (
        project_root / "job-postings" / "incoming" / job_id
    )

    if incoming_directory.exists():
        raise JobPostingError(
            f"Job posting already exists: {job_id}"
        )

    incoming_directory.mkdir(
        parents=True,
        exist_ok=False,
    )

    original_path = incoming_directory / source_name

    if source_file is not None:
        shutil.copy2(source_file, original_path)
    else:
        original_path.write_text(
            source_text,
            encoding="utf-8",
        )

    extracted_path = incoming_directory / "extracted.txt"
    extracted_path.write_text(
        source_text,
        encoding="utf-8",
    )

    metadata = {
        "job_id": job_id,
        "title": title,
        "company": company,
        "location": location,
        "url": url,
        "source_file": source_name,
        "extracted_text_file": "extracted.txt",
        "source_sha256": hashlib.sha256(
            source_text.encode("utf-8")
        ).hexdigest(),
        "imported_at": datetime.now(UTC).isoformat(),
        "analysis_status": "not_analyzed",
    }

    metadata_path = incoming_directory / "posting.yaml"

    metadata_path.write_text(
        yaml.safe_dump(
            metadata,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    return metadata


def analyze_posting(
    project_root: Path,
    job_id: str,
) -> dict[str, Any]:
    """Generate a reviewable requirement analysis."""
    incoming_directory = (
        project_root / "job-postings" / "incoming" / job_id
    )

    metadata_path = incoming_directory / "posting.yaml"
    extracted_path = incoming_directory / "extracted.txt"

    if not metadata_path.is_file() or not extracted_path.is_file():
        raise JobPostingError(
            f"Could not find imported job posting: {job_id}"
        )

    metadata = yaml.safe_load(
        metadata_path.read_text(encoding="utf-8")
    )

    source_text = extracted_path.read_text(encoding="utf-8")
    requirements = extract_requirements(source_text)

    analysis = {
        "analysis_version": 3,
        "job_id": job_id,
        "posting": {
            "title": metadata.get("title", ""),
            "company": metadata.get("company", ""),
            "location": metadata.get("location", ""),
            "url": metadata.get("url", ""),
            "source_sha256": metadata.get("source_sha256", ""),
        },
        "analysis_method": "deterministic_rules",
        "analysis_status": "draft_needs_review",
        "review_instructions": (
            "Review every requirement. Correct its classification, "
            "category, tags, and wording as needed. Resolve any "
            "classification conflicts before proceeding to matching. "
            "Add or remove requirements as needed. Extraction does "
            "not establish that the candidate possesses any "
            "qualification."
        ),
        "requirement_count": len(requirements),
        "requirements": requirements,
    }

    analyzed_directory = (
        project_root / "job-postings" / "analyzed"
    )
    analyzed_directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    analysis_path = analyzed_directory / f"{job_id}.yaml"

    analysis_path.write_text(
        yaml.safe_dump(
            analysis,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    metadata["analysis_status"] = "draft_needs_review"

    metadata_path.write_text(
        yaml.safe_dump(
            metadata,
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )

    return analysis


def list_postings(project_root: Path) -> list[dict[str, Any]]:
    """Return metadata for all imported postings."""
    incoming = project_root / "job-postings" / "incoming"

    if not incoming.exists():
        return []

    postings = []

    for metadata_path in sorted(
        incoming.glob("*/posting.yaml")
    ):
        try:
            metadata = yaml.safe_load(
                metadata_path.read_text(encoding="utf-8")
            )
        except (OSError, yaml.YAMLError):
            continue

        if isinstance(metadata, dict):
            postings.append(metadata)

    return postings


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="resumeforge-jobs",
        description="Import and analyze job postings.",
    )

    parser.add_argument(
        "--root",
        type=Path,
        help="ResumeForge project directory.",
    )

    commands = parser.add_subparsers(
        dest="command",
        required=True,
    )

    import_command = commands.add_parser(
        "import",
        help="Import a job posting.",
    )

    import_command.add_argument("--title", required=True)
    import_command.add_argument("--company", default="")
    import_command.add_argument("--location", default="")
    import_command.add_argument("--url", default="")

    source_group = import_command.add_mutually_exclusive_group(
        required=True
    )

    source_group.add_argument("--file", type=Path)
    source_group.add_argument("--text")
    source_group.add_argument(
        "--stdin",
        action="store_true",
        help="Read pasted job posting text from standard input.",
    )

    analyze_command = commands.add_parser(
        "analyze",
        help="Extract requirements from an imported posting.",
    )
    analyze_command.add_argument("job_id")

    show_command = commands.add_parser(
        "show",
        help="Display an imported posting.",
    )
    show_command.add_argument("job_id")

    commands.add_parser(
        "list",
        help="List imported job postings.",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        root = (
            args.root.expanduser().resolve()
            if args.root
            else find_project_root()
        )

        if args.command == "import":
            pasted_text = None

            if args.text is not None:
                pasted_text = args.text
            elif args.stdin:
                pasted_text = sys.stdin.read()

            metadata = import_posting(
                root,
                title=args.title,
                company=args.company,
                location=args.location,
                url=args.url,
                source_file=args.file,
                pasted_text=pasted_text,
            )

            print("Job posting imported successfully.")
            print(f"Job ID: {metadata['job_id']}")
            print(
                "Original source: "
                f"job-postings/incoming/{metadata['job_id']}/"
                f"{metadata['source_file']}"
            )
            return 0

        if args.command == "analyze":
            analysis = analyze_posting(root, args.job_id)

            print("Job posting analysis created.")
            print(
                f"Requirements found: "
                f"{analysis['requirement_count']}"
            )
            print(
                "Review file: "
                f"job-postings/analyzed/{args.job_id}.yaml"
            )
            return 0

        if args.command == "show":
            postings = list_postings(root)

            match = next(
                (
                    posting
                    for posting in postings
                    if posting.get("job_id") == args.job_id
                ),
                None,
            )

            if match is None:
                raise JobPostingError(
                    f"Job posting not found: {args.job_id}"
                )

            print(
                yaml.safe_dump(
                    match,
                    sort_keys=False,
                    allow_unicode=True,
                )
            )
            return 0

        if args.command == "list":
            postings = list_postings(root)

            if not postings:
                print("No job postings have been imported.")
                return 0

            for posting in postings:
                print(
                    f"{posting.get('job_id')} | "
                    f"{posting.get('title')} | "
                    f"{posting.get('company') or 'Unknown company'} | "
                    f"{posting.get('analysis_status')}"
                )

            return 0

    except (JobPostingError, OSError, yaml.YAMLError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    parser.error("Unknown command.")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
