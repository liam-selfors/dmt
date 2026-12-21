# R-CFG-001

**R-CFG-001** — `load_project` MUST read `<project_dir>/dmt_project.yml`, render it with `render_text` (without project or target), parse it with `yaml.safe_load`, and return a `ProjectConfig` with every default of `interface/data/ProjectFile.md`, `JinjaContext.md` and `ProfilesFile.md` applied; an optional top-level key written with no value (YAML null, such as a bare `vars:`) takes its default, as if it were omitted. A missing file MUST raise `ConfigError` with message `no dmt_project.yml found in <project_dir>`.
