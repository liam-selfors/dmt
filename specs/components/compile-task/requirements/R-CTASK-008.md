# R-CTASK-008

**R-CTASK-008** — `dmt lint` MUST compile, load the project's constraint fixtures with `constraint-fixtures` `load_fixtures(ctx.project_dir, ctx.project.fixture_paths, manifest)`, run `model-linter` `lint(manifest, project.lint, fixtures)` over the selected entities' findings, print each as `<severity> <rule> <unique id>[.<column>]: <message>` and a summary line `<n> error(s), <n> warning(s)`, and return 1 when any finding has severity `error`, else 0. A `LintConfigError` returns 3, and so does a `FixtureError`, after printing each of its messages to stderr.
