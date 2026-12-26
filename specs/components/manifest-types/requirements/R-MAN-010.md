# R-MAN-010

**R-MAN-010** — `Index` MUST have `postgres: dict | None = None` as its last field and `Manifest` MUST have `platform: dict | None = None` as its last field, after `api`; `manifest_to_dict` MUST write each key only when its value is not `None`, and `manifest_from_dict` MUST read an absent key as `None`, so a manifest without them, and every node checksum of a node whose indexes have no `postgres`, are unchanged (D18).
