# R-PKG-005

**R-PKG-005** — `install` MUST also install, recursively, the packages declared in each installed package's own `packages.yml` (locations relative to that package for `local`), each once. Two packages with the same name from different locations, or a package named like the root project, MUST raise `PackageError` naming both locations.
