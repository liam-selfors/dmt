# CLI

```
dmt export fastapi [common] --out DIR [--overwrite] [--check]
```

`[common]` is `compile-task`'s. The target must be a duckdb or postgres
one; no connection is made.

## Help

Each option carries, as its `argparse` `help`, exactly the text below. `-h` or `--help` after the verb and subcommand prints the help to stdout and returns 0.

| Argument | Help |
| --- | --- |
| `--out DIR` | Directory of the generated package, relative to the project directory; its name is the package's name |
| `--overwrite` | Replace files that dmt did not generate |
| `--check` | Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write |
