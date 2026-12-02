# R-FIX-001

**R-FIX-001** — `load_fixtures` MUST read every `*.yml` and `*.yaml` file at any depth under each of `fixture_paths` (a path that does not exist is skipped), in order of path relative to `project_dir` (`/`-separated, sorted as strings), parse each with `yaml.safe_load`, and return their fixtures in that file order and, within a file, list order. No fixture files means `[]`.
