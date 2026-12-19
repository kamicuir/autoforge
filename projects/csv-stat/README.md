# CSV Stat
Per-column statistics for CSV files, straight from the terminal.

## Why it exists
A CSV and one question: which column is empty, how wide are the strings, what is the median age? A spreadsheet is too much ceremony and a pandas one-liner is a dependency; `csv-stat` answers in one command with the standard library alone.

## Features
- Every column, or only those named with `--columns`.
- `count` and `empty` for each column, always.
- Numeric columns: `min`, `max`, `mean`, `median`.
- Text columns: shortest and longest value.
- `--json` for machines, plain text for humans; `-` reads stdin.

## Quick start

Point it at a file (`csv-stat data.csv`), narrow it (`--columns name,age`), or pipe it (`cat data.csv | csv-stat - --json`). `csv-stat --help` prints exactly:

```console
usage: csv-stat [-h] [--columns a,b] [--json] FILE

Print per-column statistics for CSV data. Reads a header row and reports count, empty count, and either numeric min/max/mean/median or shortest/longest values for each column.

positional arguments:
  FILE           Path to the CSV file, or '-' to read from stdin.

options:
  -h, --help     show this help message and exit
  --columns a,b  Comma-separated list of column names to report (default:
                 all).
  --json         Emit statistics as JSON instead of human-readable text.

Examples:
  csv-stat data.csv
  csv-stat data.csv --columns name,age
  cat data.csv | csv-stat - --json
```

## How it works
It reads the header row, then every data row, accumulating per-column counts, empty counts, and values. A column whose non-empty values all parse as numbers is summarised numerically; otherwise it falls back to shortest and longest.

## Tests
Run `python -m unittest discover` from the project root; the suite covers the CLI, stdin input, `--columns` selection and `--json` output.

## License
MIT.
