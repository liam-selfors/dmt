# R-XTASK-001

**R-XTASK-001** — `main` MUST parse arguments as `interface/cli.md` states using `compile-task` `add_common_arguments`, with the help texts given there: a missing `--out`, a value flag without a value, an unknown flag, or a missing or unknown subcommand prints usage to stderr and returns 3, and so does an `--out` whose last path component is not a Python identifier or is a keyword, naming it. `-h` prints help to stdout and returns 0. Any other exception raised while the verb runs MUST print `error: <text>` to stderr and return 1; none escapes `main`.
