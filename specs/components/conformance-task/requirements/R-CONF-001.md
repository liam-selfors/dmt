# R-CONF-001

**R-CONF-001** — `main` MUST take `argv[0]` as the verb `conformance` (any other or missing verb prints usage and returns 3) and parse the remaining arguments as `interface/cli.md` states (`--flag value` and `--flag=value`; a value flag without a value or an unknown flag prints usage and returns 3) and follow the glossary's "Exit code" (`ConnectionFailed` 4).
