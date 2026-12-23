# R-COMP-021

**R-COMP-021** — `str()` of a `Diagnostic` MUST be `<path>:<line>: <severity> <code>: <message>` when both `path` and `line` are set, `<path>: <severity> <code>: <message>` when only `path` is, and `<severity> <code>: <message>` when `path` is `null`. A `null` value is never printed, so an `E101` from a model file that fails to render, which has a path but no line, reads `models/h.yml: error E101: 'lipsum' is undefined`. A diagnostic's `path` is the model file's path relative to the project directory, with `/` separators, as `original_file_path` is, never an absolute path.
