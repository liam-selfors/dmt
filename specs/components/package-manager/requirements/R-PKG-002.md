# R-PKG-002

**R-PKG-002** — `install` MUST place each package at `<project_dir>/<packages_install_path>/<name>`, where `<name>` is the `name` in the package's own `dmt_project.yml` (read with `project-config`'s `load_project`). A package source without `dmt_project.yml` MUST raise `PackageError` naming its location. A local package is copied from `<project_dir>/<location>` excluding any `.git`, `target` and `dmt_packages` directories.
