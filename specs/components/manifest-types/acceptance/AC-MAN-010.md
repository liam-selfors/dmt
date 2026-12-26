# AC-MAN-010

Covers: R-MAN-010
Kind: generated-test

```gherkin
Given a manifest whose node has indexes ix_a (no postgres) and ix_b with postgres {"method": "gin", "opclass": ["gin_trgm_ops"]}, and platform {"postgres": {"extensions": [{"name": "pg_trgm", "schema": null}]}}
When manifest_to_dict and manifest_from_dict round-trip it
Then ix_b's postgres and the platform come back equal, ix_a's dict has no "postgres" key, a manifest with platform None has no "platform" key, and a node whose only index is ix_a has the same checksum as before this field existed (the checksum of the same node built without the field)
```
