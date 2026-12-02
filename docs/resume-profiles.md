
# Resume Profiles

ResumeForge uses configurable resume profiles to organize approved
career information for different application contexts.

Profiles change presentation and section ordering. They do not change
the underlying career records or matching results.

## Available profiles

| Profile | Purpose |
| --- | --- |
| `usajobs` | Federal-oriented resume organization |
| `corporate` | Conventional corporate resume organization |
| `technical` | Technology-focused resume organization |
| `general` | Balanced professional resume organization |

The default profile is `general`.

## Generating with a profile

```bash
python -m resumeforge.resume_generation profiles

python -m resumeforge.resume_generation generate JOB_ID

python -m resumeforge.resume_generation generate JOB_ID --profile usajobs

python -m resumeforge.resume_generation generate JOB_ID --profile corporate

python -m resumeforge.resume_generation generate JOB_ID --profile technical

python -m resumeforge.resume_generation generate JOB_ID --profile general
```

Use `--overwrite` only when intentionally replacing an existing output.

## Profile configuration

Profiles are stored in:

```text
config/resume_profiles/
```

Each profile is a YAML file containing:

- `profile_id`: Stable identifier used by the CLI.
- `name`: Human-readable profile name.
- `version`: Profile configuration version.
- `description`: Intended use.
- `section_order`: Ordering of all supported resume sections.
- `enabled_sections`: Sections permitted in the generated resume.

Section identifiers must match the identifiers supported by ResumeForge.

Unknown or duplicate sections, missing section-order entries, and
invalid profile definitions prevent generation.

## Content preservation

Profiles do not select career records. Record selection remains controlled
by the approved Phase 5A selection file.

All approved content must remain represented in the generated resume.
If a profile disables a section that contains rendered content, generation
stops with an error rather than silently omitting that content.

The profile does not modify:

- Master career records.
- Job posting source files.
- Reviewed job requirements.
- Matching reports.
- Approved selection decisions.

## Reproducibility

Each generated manifest records:

- Profile ID.
- Profile name.
- Profile version.
- Section order.
- Enabled sections.

Keep profile configuration changes versioned in Git. If a profile's
presentation rules change materially, increment its version.

## USAJobs limitations

The initial USAJobs profile provides a federal-oriented section order.
It does not yet claim full USAJOBS or federal hiring compliance.

Federal announcements can specify particular requirements for employment
history, hours worked, dates, specialized experience, education, and
supporting documentation. These requirements need dedicated support before
ResumeForge can describe an output as fully compliant.
