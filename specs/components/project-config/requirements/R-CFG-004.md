# R-CFG-004

**R-CFG-004** — `find_profiles_dir` MUST return the first of these directories that contains a `profiles.yml` file: `profiles_dir` when given; the value of `VAR-DMT-PROFILES-DIR` when set; `project_dir`; `~/.dmt`; `~/.dbt` (home from `Path.home()`). When `profiles_dir` is given and has no `profiles.yml`, it MUST raise `ConfigError` rather than fall through.
