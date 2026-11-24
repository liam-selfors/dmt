# R-PKG-007

**R-PKG-007** — Every `PackageError` message that contains a package URL MUST show it with its userinfo (`user:password@` after the scheme) removed, and git MUST run with `GIT_TERMINAL_PROMPT=0` so a failed clone never waits for credentials.
