# AC-DTASK-017

Covers: R-DTASK-009
Kind: generated-test

```gherkin
Given the environment variable COLUMNS set to "200" (monkeypatch), so argparse wraps no help line
When main runs [v, "--help"] for each v of debug, plan, apply, test and unlock, and ["test", "-h"]
Then each returns 0, and each stdout, with every run of whitespace made one space, contains the Help text of `--project-dir` and of each other argument `interface/cli.md` gives that verb (plan: `--select`, `--exclude`, `--state`, `--offline`, `--detailed-exitcode`, `--preflight`, `--sample-size`; apply: `--select`, `--exclude`, `--state`, `--allow-destructive`, `--plan`, `--break-lock`, `--preflight`, `--sample-size`, `--skip-convergence-check`; test: `--select`, `--exclude`, `--all`, `--sample-size`, `--fixtures`)
```
