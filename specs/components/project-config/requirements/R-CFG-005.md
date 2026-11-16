# R-CFG-005

**R-CFG-005** — `load_target` MUST read `profiles.yml` from `find_profiles_dir`, render it with `render_text` (with `project`, without `target`), select the profile named by `project.profile`, and select the target named by the `target` argument, else `VAR-DMT-TARGET`, else the profile's `target` key. It MUST raise `ConfigError` naming what is missing when there is no profiles file, the profile is absent, the target is absent, or the output lacks `type` or `schema`, and when `type` is not an adapter type from the glossary (message lists the valid types).
