# R-DTASK-009

**R-DTASK-009** — For every verb of `interface/cli.md`, each option and positional argument MUST carry, as its `argparse` `help`, exactly the text the Help table of `interface/cli.md` gives it, and `-h` or `--help` after the verb or subcommand MUST print that help to stdout and make `main` return 0, never 3 and never raising `SystemExit`.
