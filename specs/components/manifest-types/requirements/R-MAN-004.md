# R-MAN-004

**R-MAN-004** — `node_checksum(n)` MUST return `"sha256:"` followed by the lowercase hex SHA-256 of the canonical JSON (sorted keys, no whitespace, UTF-8) of the node dict with `original_file_path` removed. Two nodes differing only in `original_file_path` MUST have equal checksums; any other difference MUST change it.
