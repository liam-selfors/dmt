# R-DOCT-001

**R-DOCT-001** — `main` MUST parse arguments as `interface/cli.md` states using `compile-task` `add_common_arguments`: `--flag value` and `--flag=value` forms; a value flag without a value, an unknown flag, a missing or unknown subcommand, an unknown `--format` or `--column-mode`, or a non-integer `--port` prints usage to stderr and returns 3. Exit codes follow the glossary's "Exit code".
