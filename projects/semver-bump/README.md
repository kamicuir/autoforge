# Semver Bump CLI

A tiny, dependency-free command-line tool for comparing, bumping, and sorting semantic versions.

## Why it exists

Release scripts and CI pipelines often need to compare or bump versions without pulling in a
full package manager. `semver-bump` is a single Python file with no third-party dependencies,
so it runs anywhere Python 3.9+ is available and behaves predictably.

## Features

- `compare A B` — prints `-1`, `0`, or `1` using SemVer precedence rules.
- `bump VERSION part` — bumps `major`, `minor`, or `patch` and resets lower parts.
- `sort` — reads one version per line from stdin and prints them in ascending order.
- Prerelease identifiers are supported (`1.2.3-alpha.1` sorts before `1.2.3`).
- Invalid versions exit with status `2` and a clear error message on stderr.

## Quick start

```console
$ semver-bump --help
usage: semver-bump [-h] COMMAND ...

Work with semantic versions (major.minor.patch with optional -prerelease).

positional arguments:
  COMMAND
    compare   compare two versions and print -1, 0, or 1
    bump      bump a version's major, minor, or patch part
    sort      read versions from stdin and print them in ascending order

options:
  -h, --help  show this help message and exit

$ semver-bump compare 1.2.3 1.10.0
-1

$ semver-bump bump 1.2.3 minor
1.3.0

$ printf '1.10.0\n1.2.3\n1.2.3-alpha.1\n' | semver-bump sort
1.2.3-alpha.1
1.2.3
1.10.0
```

## How it works

Versions are parsed as `major.minor.patch` with an optional `-prerelease` suffix. Numeric
parts are compared as integers, and prerelease identifiers are compared per the SemVer
specification (numeric identifiers numerically, others lexically, with a release ranking
above any prerelease). `bump` increments the requested part and zeroes the parts below it.

## Tests

Run the test suite with:

```console
$ python -m unittest discover
```

## License

MIT
