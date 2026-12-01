# AC-CTASK-010

Covers: R-CTASK-010
Kind: generated-test

```gherkin
Given the environment variable COLUMNS set to "200" (monkeypatch), so argparse wraps no help line
When main runs [v, "--help"] for each v of parse, compile, ls, lint, deps, clean and schema, and ["compile", "-h"]
Then each returns 0, and the stdout of each verb but schema, with every run of whitespace made one space, contains the Help text of each common argument and of each other argument `interface/cli.md` gives that verb (compile and ls: `--select`, `--exclude`, `--state`; lint: `--select`, `--exclude`; ls also `--output`; deps `--upgrade`)
```
