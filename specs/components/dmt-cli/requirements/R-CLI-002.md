# R-CLI-002

**R-CLI-002** — `dmt --version` and `dmt -V` MUST print `dmt 0.1.0a6` and return 0; `dmt` with no arguments, `dmt help`, `dmt --help` and `dmt -h` MUST print `usage: dmt <verb> [args]` and one line per verb (`  <verb padded to 12> <description>`) and return 0; an unknown verb or an option other than these MUST print `dmt: unknown verb <x>` and the usage line to stderr and return 3 (`interface/cli.md`).
