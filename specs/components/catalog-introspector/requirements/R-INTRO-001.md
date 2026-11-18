# R-INTRO-001

**R-INTRO-001** — `schemas_for` MUST take the schemas of the manifest's `entity` nodes (never `source` nodes) in sorted unique-id order, then the `extra` names in their given order (`None` meaning none), keep the first spelling of each name compared case-insensitively, and return them sorted by `name.lower()` (ties by `name`).
