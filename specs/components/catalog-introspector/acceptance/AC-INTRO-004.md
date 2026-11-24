# AC-INTRO-004

Covers: R-INTRO-003
Kind: generated-test

`mtfile` is `gen/manifest-types/manifest_types.py` (or its package `__init__.py`) under the tool root. `other/manifest_types.py` is a temp module whose `new_metadata` and `write_manifest` raise `RuntimeError`. The test restores `sys.modules["manifest_types"]` afterwards.

```gherkin
Given sys.modules["manifest_types"] is a module loaded by file path from mtfile, and a catalog Manifest of one table node built from it
When write_catalog(catalog, <tmp>/target) is called
Then <tmp>/target/catalog.json is written and sys.modules["manifest_types"] is that same module object
```

```gherkin
Given sys.modules["manifest_types"] is other/manifest_types.py, a fake connection whose query returns [], and a fake dialect whose introspection_queries returns {"tables": "q"} and whose build_catalog returns types.SimpleNamespace(metadata=None)
When introspect(connection, dialect, ["core"]) is called
Then it returns that namespace with metadata a dict holding dmt_schema_version, and sys.modules["manifest_types"].__file__ resolves to mtfile
```
