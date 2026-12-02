# CLI

```
dmt docs generate [common] [--with-plan] [--dbt-manifest FILE] [--catalog] [--title TEXT]
dmt docs serve [common] [--host HOST] [--port N] [--open]
dmt erd export [common] --format mermaid|dbml|plantuml|dot|svg [--column-mode all|keys|none] [--select S ...] [--exclude S ...] [--out FILE] [--check]
```

`[common]` is `compile-task`'s.

## Help

Each option and positional argument carries, as its `argparse` `help`, exactly the text below (none contains `%`). `-h` or `--help` after the verb and subcommand prints the help to stdout and returns 0.

| Argument | Help |
| --- | --- |
| `--with-plan` (docs generate) | Overlay target/plan.json on the diagram and add a Changes tab |
| `--dbt-manifest FILE` (docs generate) | Link entities to the dbt sources and models in this manifest.json |
| `--catalog` (docs generate) | Introspect the target and write target/catalog.json |
| `--title TEXT` (docs generate) | Page title (default: the project name and "data model") |
| `--host HOST` (docs serve) | Address to listen on (default: 127.0.0.1) |
| `--port N` (docs serve) | Port to listen on (default: 8080) |
| `--open` (docs serve) | Open the site in a web browser |
| `--format` (erd export) | Diagram format: mermaid, dbml, plantuml, dot or svg |
| `--column-mode` (erd export) | Columns shown: all (default), keys or none |
| `--select`, `-s` S (erd export) | Include the entities these selectors match (repeatable) |
| `--exclude S` (erd export) | Leave out the entities these selectors match (repeatable) |
| `--out FILE` (erd export) | Write the diagram to FILE instead of stdout |
| `--check` (erd export) | Write nothing; exit 1 with a diff when FILE differs from the diagram dmt would write |
