# CLI

```
dmt debug  [common]
dmt plan   [common] [--select S ...] [--exclude S ...] [--state DIR] [--offline] [--detailed-exitcode] [--preflight] [--sample-size N]
dmt apply  [common] [--select S ...] [--exclude S ...] [--state DIR] [--allow-destructive] [--plan FILE] [--break-lock] [--preflight] [--sample-size N] [--skip-convergence-check]
dmt test   [common] [--select S ...] [--exclude S ...] [--all] [--sample-size N] [--fixtures]
dmt unlock [common]
```

`[common]` and `--select`/`--exclude`/`--state` are as in
`compile-task`'s `interface/cli.md`. `--offline` plans against an empty
catalog without connecting. `--state DIR` supplies the previous manifest
from `DIR/manifest.json` instead of the audit table.

## Help

Each option and positional argument carries, as its `argparse` `help`, exactly the text below (none contains `%`). `-h` or `--help` after the verb prints the help to stdout and returns 0.

| Argument | Help |
| --- | --- |
| `--select`, `-s` S | Include the entities these selectors match (repeatable) |
| `--exclude S` | Leave out the entities these selectors match (repeatable) |
| `--state DIR` | Read the previous manifest from DIR/manifest.json instead of the audit table |
| `--offline` (plan) | Plan against an empty catalog without connecting |
| `--detailed-exitcode` (plan) | Exit 2 when the plan has changes and 0 when it has none (1 still means an error) |
| `--preflight` (plan, apply) | Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do |
| `--skip-convergence-check` (apply) | Do not re-plan after a successful apply to confirm nothing is left to change |
| `--allow-destructive` (apply) | Allow steps that drop or rebuild objects or narrow types |
| `--plan FILE` (apply) | Apply this saved plan.json, refused when it is stale |
| `--break-lock` (apply) | Release a stale deploy lock before applying |
| `--all` (test) | Also test constraints the target enforces natively, and NOT NULL columns |
| `--sample-size N` (plan, apply, test) | Violating rows to report per failing test (default: 5) |
| `--fixtures` (test) | Run the project's constraint fixtures instead of the integrity tests |
