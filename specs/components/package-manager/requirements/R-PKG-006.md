# R-PKG-006

**R-PKG-006** — `install` MUST replace the whole install directory atomically as `constraints.md` states, so packages no longer declared disappear and a failure leaves the previous directory unchanged. `clean` MUST delete the install directory if present and do nothing otherwise.
