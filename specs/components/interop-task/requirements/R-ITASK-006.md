# R-ITASK-006

**R-ITASK-006** — Each subcommand MUST carry, as its `argparse` `help`, exactly the text the Subcommands table of `interface/cli.md` gives it. For every verb and subcommand of `interface/cli.md`, each option and positional argument MUST carry, as its `argparse` `help`, exactly the text the Help table of `interface/cli.md` gives it, and `-h` or `--help` after the verb or subcommand MUST print that help to stdout and make `main` return 0, never 3 and never raising `SystemExit`.
