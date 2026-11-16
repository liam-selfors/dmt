# R-STATE-001

**R-STATE-001** — `compare` MUST put each unique id of `current` that is absent from `previous` in `new`; each present in both with a different `manifest-types` `node_checksum` in `modified`; each present in both with equal checksums in `unchanged`; and each unique id of `previous` absent from `current` in `removed`.
