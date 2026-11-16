# CLI

```
dmt debug  [common]
dmt plan   [common] [--select S ...] [--exclude S ...] [--state DIR] [--offline]
dmt apply  [common] [--select S ...] [--exclude S ...] [--state DIR] [--allow-destructive] [--plan FILE] [--break-lock]
dmt test   [common] [--select S ...] [--exclude S ...] [--all] [--sample-size N]
dmt unlock [common]
```

`[common]` and `--select`/`--exclude`/`--state` are as in
`compile-task`'s `interface/cli.md`. `--offline` plans against an empty
catalog without connecting. `--state DIR` supplies the previous manifest
from `DIR/manifest.json` instead of the audit table.
