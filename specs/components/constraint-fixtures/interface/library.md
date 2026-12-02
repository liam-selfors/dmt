# Library

```
load_fixtures(project_dir: str, fixture_paths: list, manifest: Manifest) -> list
run_fixtures(fixtures: list, manifest: Manifest, modes: dict, connection, dialect, *, select: list = None, repo_root: str = None) -> FixtureRun
class FixtureError(ValueError)
```

`load_fixtures` returns `Fixture`s (`interface/data/Fixture.md`) from the
fixture files (`interface/data/FixtureFile.md`) under `fixture_paths`
(each relative to `project_dir`). `manifest` is a `manifest-types`
`Manifest`. `modes` maps entity unique id to its resolved modes, as
`integrity-tests` `build_tests` takes them. `connection` is a
`connectors` `Connection`; only these members are used:
`execute(sql, params=None)` (`params` a list bound to `?` placeholders;
a database error raises), `query(sql, params=None)` (a list of dicts
keyed by lower-cased column name), `begin()`, `rollback()` and the
attribute `adapter_type`. `dialect` is a `dialect-core` dialect
object; `run_fixtures` binds it to `manifest`. `select` is a list of
entity unique ids or `None` for all. `FixtureError` has attribute
`messages` (list of str); `str()` joins them with newlines.
