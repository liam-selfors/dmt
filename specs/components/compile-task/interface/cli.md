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

## Help

Each option and positional argument carries, as its `argparse` `help`, exactly the text below (none contains `%`). `-h` or `--help` after the verb prints the help to stdout and returns 0.

| Argument | Help |
| --- | --- |
| `--project-dir DIR` (common) | Directory holding dmt_project.yml (default: the current directory) |
| `--profiles-dir DIR` (common) | Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project directory, ~/.dmt, then ~/.dbt) |
| `--target NAME` (common) | Target of the profile to use (default: DMT_TARGET, then the profile's target) |
| `--vars YAML` (common) | Project variables as a YAML mapping, e.g. '{region: eu}' |
| `--log-format text\|json` (common) | Log output format: text or json |
| `--log-level LEVEL` (common) | Lowest log level shown: debug, info, warn or error (default: info) |
| `--select`, `-s` S | Include the nodes these selectors match (repeatable) |
| `--exclude S` | Leave out the nodes these selectors match (repeatable) |
| `--state DIR` | Directory holding a previous manifest.json, compared by state: selectors |
| `--output` (ls) | Output format: name (default), id, path or json |
| `--upgrade` (deps) | Ignore package-lock.yml and resolve every package again |
