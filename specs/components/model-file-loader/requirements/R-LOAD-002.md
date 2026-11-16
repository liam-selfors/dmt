# R-LOAD-002

**R-LOAD-002** — An installed package is a directory directly under `<project_dir>/<packages_install_path>/` containing a `dmt_project.yml`. Its package name and model paths MUST be read from that file's `name` and `model-paths` (default `["models"]`) using `project-config`'s `load_project`. A directory there without `dmt_project.yml` MUST be skipped. Two packages with the same name (including one named like the root project) MUST raise `LoadError` naming both directories.
