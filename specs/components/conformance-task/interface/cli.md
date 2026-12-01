# CLI

```
dmt conformance [common] [--keep]
```

`[common]` is `compile-task`'s. `main` receives `argv` with the verb first, e.g.
`["conformance", "--keep"]`. The project's model files are not used;
only its profile and target are.

## Help

Each option and positional argument carries, as its `argparse` `help`, exactly the text below (none contains `%`). `-h` or `--help` after the verb prints the help to stdout and returns 0.

| Argument | Help |
| --- | --- |
| `--keep` | Keep the scratch schema after the run |
