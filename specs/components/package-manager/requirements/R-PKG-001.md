# R-PKG-001

**R-PKG-001** — `read_packages` MUST parse `<project_dir>/packages.yml` per `interface/data/PackagesFile.md` and raise `PackageError` (naming the file and the entry index) when the top level is not a mapping with a `packages` list, or an entry has neither or both of `local` and `git`, or a git entry lacks `revision`, or an entry has an unknown key.
