# R-PKG-003

**R-PKG-003** — For a git package, `install` MUST clone `location`, check out the lock file's `commit` for that entry when the lock applies (R-PKG-004), else `revision`, record `git rev-parse HEAD` as `commit`, and copy `subdirectory` (or the repository root) excluding `.git`. A failing git command MUST raise `PackageError` with the command's stderr and the location with userinfo removed.
