# Cron Explain

Parse 5-field cron expressions and explain when they will next fire.

## Why it exists

Cron syntax is compact but easy to get subtly wrong. `cron-explain` validates an expression, renders a human-readable description, and lists the next matching times from a reference timestamp so you can verify a schedule before shipping it.

## Features

- Strict 5-field cron parsing: minute, hour, day-of-month, month, day-of-week
- Supports lists, ranges, steps, wildcards, and month/weekday names
- Plain-English description of the schedule
- Deterministic `next` calculation from an explicit `--from` timestamp
- Clear error messages and non-zero exit codes for invalid expressions

## Quick start

```console
$ python -m cron_explain explain "*/15 9-17 * * 1-5"
minute 0,15,30,45, hour 9,10,11,12,13,14,15,16,17, day 1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31, month 1,2,3,4,5,6,7,8,9,10,11,12, weekday 1,2,3,4,5

$ python -m cron_explain next "0 6 * * *" --from 2026-12-19T00:00:00 --count 3
2026-12-19T06:00:00
2026-12-20T06:00:00
2026-12-21T06:00:00

$ python -m cron_explain next "61 * * * *"
cron-explain: invalid minute field: 61
```

## How it works

Each field is expanded into a sorted set of allowed integers. The next-fire search advances one minute at a time from the supplied reference time until every field matches, with a bounded search window to avoid runaway loops.

## Tests

```console
$ python -m unittest discover -s tests -t .
```

## License

MIT. See LICENSE.txt.
