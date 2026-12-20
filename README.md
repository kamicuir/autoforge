# autoforge

> AI-forged, test-verified small developer tools — one new project every 3 days.

Every three days a GitHub Actions workflow asks a large language model to design a new, self-contained Python tool. It writes the returned files, runs the generated unit tests and a CLI smoke test, and only then commits and publishes the project here. A project that fails verification is sent back to the model for repair and is never published broken.

## Projects

<!-- PROJECTS:START -->

| Project | Pitch | Added |
|---|---|---|
| [Cron Explain](projects/cron-explain/) | Parse 5-field cron expressions and explain when they will next fire. | 2026-12-19 |
| [INI Doctor](projects/ini-doctor/) | Validate, normalize, and lint INI configuration files straight from the command line. | 2026-12-19 |
| [CSV Stat](projects/csv-stat/) | Per-column statistics for CSV files, straight from the command line. | 2026-12-19 |
| [Semver Bump CLI](projects/semver-bump/) | Compare, bump, and sort semantic versions from the command line. | 2026-12-19 |
| [JSONL Query](projects/jsonl-query/) | Filter and project JSON Lines records from the command line with dot-path queries. | 2026-12-20 |

<!-- PROJECTS:END -->

## How it works

- `.github/workflows/forge.yml` runs daily at 03:00 UTC. `scripts/cadence.py` only lets it forge when at least 60 hours have passed since the last successful scheduled run, giving roughly one project every 3 days without month-boundary cron drift. Manual dispatches always run and never shift the schedule.
- `scripts/forge.py` calls an OpenAI-compatible chat completions endpoint, validates the returned JSON project (schema, safe paths, size limits), writes it under `projects/<slug>/`, runs `python -m unittest discover -s tests -t .` and `python -m <package> --help`, and asks the model to repair the project (up to two repair rounds) if anything fails.
- Published projects use only the Python standard library and are deterministic.
- Failures are retried three times and reported as a GitHub issue labelled `forge-alert`; the next successful run comments on and closes the issue automatically.
- Every run publishes a job summary, a `forge-report-<run id>` artifact (kept 90 days) and full workflow logs.

## Repository layout

```text
.
├── .github/workflows/forge.yml   # 3-day schedule, retries, summary, artifact, alerts
├── projects/                     # one directory per published project
│   └── <slug>/                   # code, tests, README.md, LICENSE, meta.json
└── scripts/
    ├── cadence.py                # 60-hour gate between scheduled runs
    ├── forge.py                  # generate → validate → test → repair → publish
    └── notify_issue.py           # failure alert and recovery issue handling
```

## Adding a project manually

```bash
python scripts/forge.py --report-dir forge-report
```

Requires `BEICHEN_API_KEY` (model endpoint key) and `GITHUB_TOKEN` with `contents: write`.

## License

MIT
