# R-LOAD-001

**R-LOAD-001** — `discover` MUST return, for the root project and then for each installed package in name order, every file whose name ends in `.yml` or `.yaml` under each of that package's model paths, recursively, skipping any directory or file whose name starts with `.`, sorted by `rel_path` within each package. The root project's package name is `project.name`.
