# R-CTASK-007

**R-CTASK-007** — `dmt ls` MUST compile, select with `selector-engine` `select(manifest, select, exclude, previous=<state-compare load_state(--state) or None>)`, and print one line per selected node: its `name` (`--output name`, default), unique id (`id`), `original_file_path` (`path`), or a JSON array of `{unique_id, name, schema, resource_type, path}` objects (`json`). A `SelectorError` returns 3. When the project does not compile, it prints the diagnostics to stderr with `print_diagnostics`, nothing to stdout, and returns 1.
