# R-CTASK-005

**R-CTASK-005** — `dmt parse` MUST load every model file with `model-file-loader` `load_all` and validate each with `model-schema` `validate`, print each issue as `<rel_path>:<line>: error E102: <message>`, then `Parsed <n> model file(s)`; it returns 1 when any issue or `LoadError` occurred, else 0. It needs no target.
