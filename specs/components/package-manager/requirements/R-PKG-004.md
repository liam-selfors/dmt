# R-PKG-004

**R-PKG-004** — The lock applies when `package-lock.yml` exists, `upgrade` is false, and its `packages_sha256` equals the SHA-256 of the current `packages.yml` bytes. After a successful install, `install` MUST write `package-lock.yml` per `interface/data/PackagesFile.md` with one entry per declared git package of the root project, in declaration order.
