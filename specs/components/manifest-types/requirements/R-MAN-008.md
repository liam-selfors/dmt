# R-MAN-008

**R-MAN-008** — A `Manifest`'s `api` MUST be kept as given: `manifest_to_dict` MUST add the key `api` holding an equal value only when it is not `None`, and `manifest_from_dict` MUST set `api` to the value of that key, or `None` when it is absent or null. It MUST NOT be checked or changed, and MUST NOT affect any `node_checksum`.
