# R-CTASK-001

**R-CTASK-001** — `main` MUST parse `argv` with `argparse` exactly as `interface/cli.md` states: flags accept both `--flag value` and `--flag=value`; a value-taking flag given without a value, an unknown flag, a missing or unknown verb, or a malformed `--vars` MUST print a usage error to stderr and return 3; `-h`/`--help` prints help and returns 0. Return codes otherwise follow the glossary's "Exit code".
