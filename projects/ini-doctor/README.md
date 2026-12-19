# INI Doctor

Validate and normalize INI-style configuration files from the command line.

## Why it exists

Hand-edited INI files drift: duplicate keys sneak in, sections get repeated, stray lines break parsers, and required settings go missing. INI Doctor catches those problems with line numbers and can rewrite a file into a predictable canonical form.

## Features

- Reports duplicate sections and duplicate keys with line numbers.
- Flags malformed lines (anything that is not a section header, key/value pair, or comment).
- Checks for missing required keys via `--require key1,key2`.
- Exits with status 1 when any problem is found, 0 otherwise.
- `normalize` prints a canonical form: trimmed whitespace, lowercase keys, single blank line between sections.
- Pure Python 3.9+ standard library, no dependencies.

## Quick start

```text
$ ini-doctor --help
usage: ini-doctor [-h] COMMAND ...

Validate and normalize INI-style configuration files.

positional arguments:
  COMMAND
    check      validate a file and report problems
    normalize  print a canonical form of the file

options:
  -h, --help   show this help message and exit
```

Validate a file and require specific keys:

```text
$ ini-doctor check app.ini --require host,port
```

Print a canonical version of the file:

```text
$ ini-doctor normalize app.ini
```

## How it works

The parser reads the file line by line, tracking the current section. Section headers (`[name]`), key/value pairs (`key = value`), and comments (`;` or `#`) are recognized; anything else is reported as malformed. Duplicate sections and keys are recorded with their line numbers. `check` prints each problem and exits 1 if any exist. `normalize` re-emits the parsed structure with trimmed values, lowercase keys, and one blank line between sections.

## Tests

Run the test suite with:

```text
$ python -m unittest discover
```

## License

MIT
