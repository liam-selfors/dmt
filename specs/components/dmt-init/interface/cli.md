# CLI

```
dmt init NAME [--adapter TYPE] [--dir DIR]
```

`NAME` is the project name (a model-file name); `--adapter` defaults to
`duckdb`; `--dir` defaults to `./NAME`.

## Help

Each option and positional argument carries, as its `argparse` `help`, exactly the text below (none contains `%`). `-h` or `--help` after the verb prints the help to stdout and returns 0.

| Argument | Help |
| --- | --- |
| `NAME` | Name of the new project |
| `--adapter TYPE` | Warehouse adapter of the dev target (default: duckdb) |
| `--dir DIR` | Directory to create (default: ./NAME) |
