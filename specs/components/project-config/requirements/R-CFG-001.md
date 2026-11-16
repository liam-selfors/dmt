# R-CFG-001

**R-CFG-001** — `load_project` MUST read `<project_dir>/dmt_project.yml`, render it with `render_text` (without project or target), parse it with `yaml.safe_load`, and return a `ProjectConfig` with every default of `interface/data/ProjectFile.md`, `JinjaContext.md` and `ProfilesFile.md` applied. A missing file MUST raise `ConfigError` with message `no dmt_project.yml found in <project_dir>`.
