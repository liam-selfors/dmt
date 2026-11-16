# R-CTASK-008

**R-CTASK-008** — `dmt lint` MUST compile, run `model-linter` `lint(manifest, project.lint)` over the selected entities' findings, print each as `<severity> <rule> <unique id>[.<column>]: <message>` and a summary line `<n> error(s), <n> warning(s)`, and return 1 when any finding has severity `error`, else 0. A `LintConfigError` returns 3.
