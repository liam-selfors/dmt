# R-ITASK-001

**R-ITASK-001** — `main` MUST parse arguments as `interface/cli.md` states using `compile-task` `add_common_arguments`: `--flag value` and `--flag=value` forms; a value flag without a value, a missing required flag, an unknown flag or a missing/unknown subcommand prints usage to stderr and returns 3; `--dialect` must be an adapter type (else 3). Exit codes follow the glossary's "Exit code" (`ConnectionFailed` 4; `ReverseEngineerError`, `DbtImportError` 1).
