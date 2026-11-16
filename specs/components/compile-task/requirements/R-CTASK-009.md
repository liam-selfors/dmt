# R-CTASK-009

**R-CTASK-009** — `dmt deps` MUST run `package-manager` `install(project, upgrade=--upgrade)` and print `Installed <name> (<kind>[ <commit>])` per package, or `No packages to install`; `dmt clean` MUST remove `<target_dir>` and the packages install directory and print what it removed; `dmt schema` MUST print `model-schema` `json_schema()` as indented JSON and needs no project. A `PackageError` returns 1.
