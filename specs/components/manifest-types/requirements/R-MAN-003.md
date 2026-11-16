# R-MAN-003

**R-MAN-003** — `write_manifest` MUST write the deterministic JSON described in `constraints.md`, creating parent directories, and `read_manifest` MUST return the manifest it wrote. `read_manifest` MUST raise `ManifestFormatError` naming the path for a missing file or invalid JSON.
