# R-LOAD-003

**R-LOAD-003** — `load_file` MUST read the file as UTF-8, render it with `project-config`'s `render_text` (passing the root `project`, the `target`, and `source_name` = the file path), and parse the result. Any `ConfigError` from rendering MUST be re-raised as `LoadError` with the same message and the file path.
