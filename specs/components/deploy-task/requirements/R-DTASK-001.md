# R-DTASK-001

**R-DTASK-001** — `main` MUST parse arguments as `interface/cli.md` states with `compile-task`'s `add_common_arguments`: `--flag value` and `--flag=value` forms; a value flag without a value, an unknown flag (flags are never matched by prefix, so an abbreviation such as `--offl` for `--offline` is unknown), or a missing/unknown verb prints usage to stderr and returns 3; `--sample-size` must be a positive integer (else 3). Exit codes follow the glossary's "Exit code": `ConfigError` and `SelectorError` 3, `ConnectionFailed` 4, `PolicyRefused` and `LockHeld` 2.
