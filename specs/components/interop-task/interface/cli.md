# CLI

```
dmt import warehouse [common] --schema S [--schema S ...] --out DIR [--overwrite] [--fold-case lower|preserve] [--no-constraint-names]
dmt import ddl [common] --dialect TYPE --out DIR [--default-schema S] [--overwrite] FILE [FILE ...]
dmt dbt export [common] --out DIR [--contracts] [--no-dbt-utils] [--overwrite] [--check]
dmt dbt lineage [common] --dbt-manifest FILE
```

`[common]` is `compile-task`'s; `import ddl` needs no target.

## Subcommands

Each subcommand carries, as its `argparse` `help`, exactly this text, so `dmt import --help` and `dmt dbt --help` describe it.

| Subcommand | Help |
| --- | --- |
| `import warehouse` | Write model files for the tables of a database target |
| `import ddl` | Write model files for the CREATE TABLE statements in SQL files |
| `dbt export` | Write dbt YAML (sources and tests) for the model |
| `dbt lineage` | List the dbt sources and models linked to each entity |

## Help

Each option and positional argument carries, as its `argparse` `help`, exactly the text below (none contains `%`). `-h` or `--help` after the verb and subcommand prints the help to stdout and returns 0.

| Argument | Help |
| --- | --- |
| `--schema S` (import warehouse) | Schema to import (repeatable) |
| `--out DIR` (import warehouse, import ddl) | Directory for the model files, relative to the project directory |
| `--overwrite` (import, dbt export) | Replace files that already exist |
| `--fold-case` (import warehouse) | Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve) |
| `--no-constraint-names` (import warehouse) | Leave constraint and index names out of the model files |
| `--dialect TYPE` (import ddl) | SQL dialect of the files, as an adapter type |
| `--default-schema S` (import ddl) | Schema for tables that name none (default: public) |
| `FILE` (import ddl) | DDL file to import (one or more) |
| `--out DIR` (dbt export) | Directory for the dbt YAML files |
| `--contracts` (dbt export) | Also write model contracts with enforced column types and constraints |
| `--no-dbt-utils` (dbt export) | Use only dbt's builtin tests, never dbt_utils tests |
| `--check` (dbt export) | Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write |
| `--dbt-manifest FILE` (dbt lineage) | The dbt manifest.json to read |
