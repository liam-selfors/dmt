# R-MAN-007

**R-MAN-007** — Fields not given at construction MUST take the defaults `interface/library.md` lists. Text MUST be written as UTF-8 without `\u` escapes, both in `write_manifest` output and in the canonical JSON `node_checksum` hashes. `write_manifest` MUST succeed when the parent directory already exists. Every `ManifestFormatError` from `read_manifest` MUST include the path in its message.
