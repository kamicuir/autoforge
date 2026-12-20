# JSONL Query

Filter and project JSON Lines records from the command line, using nothing but the Python standard library.

## Why it exists

JSON Lines is the default shape of logs, exports, and datasets, but `grep` cannot see structure and `jq` is another install with another language to learn. `jsonl-query` does the two things you usually need — keep records where a nested field compares a certain way, and keep only the fields you care about — in one small, predictable command.

## Features

- `--where PATH OP VALUE` filters on dot-separated paths like `user.age`.
- Operators: `==`, `!=`, `>`, `>=`, `<`, `<=`, `contains`.
- `--select PATH1,PATH2` projects each record down to the listed paths.
- Reads a file, or `-` for stdin; writes one JSON object per line.
- Exits `1` on malformed JSON input, so it composes in pipelines.

## Quick start

```console
$ cat data.jsonl
{"name": "ada", "age": 36}
{"name": "bob", "age": 12}

$ jsonl-query data.jsonl --where age '>=' 18
{"name": "ada", "age": 36}
$ jsonl-query data.jsonl --select name
{"name": "ada"}
{"name": "bob"}
```

`jsonl-query --help` prints the full usage text and examples.

## How it works

Each line is parsed with `json.loads`; blank lines are skipped. A `--where` path is resolved segment by segment and the operator is applied to the leaf value. With `--select`, only the requested paths are copied into the output object, keeping the original nesting. Records that fail the filter are dropped; a line that is not valid JSON ends the run with exit code `1`.

## Tests

The `unittest` suite covers path resolution, every operator, projection, stdin, and the malformed-JSON exit code; run it with `python -m unittest discover -s tests`.

## License

MIT
