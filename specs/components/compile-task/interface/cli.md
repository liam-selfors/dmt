# CLI

```
dmt parse   [common]
dmt compile [common] [--select S ...] [--exclude S ...] [--state DIR]
dmt ls      [common] [--select S ...] [--exclude S ...] [--state DIR] [--output name|id|path|json]
dmt lint    [common] [--select S ...] [--exclude S ...]
dmt deps    [common] [--upgrade]
dmt clean   [common]
dmt schema
```

`[common]` is: `--project-dir DIR` (default `.`), `--profiles-dir DIR`,
`--target NAME`, `--vars YAML` (a YAML mapping, e.g. `'{region: eu}'`),
`--log-format text|json`, `--log-level debug|info|warn|error`
(default `info`). `--select`/`--exclude` take one or more values and may
repeat (`-s` is short for `--select`).
