# Library

```
lint(manifest: Manifest, config: dict = None, fixtures: list = None) -> list
rules() -> list
class LintConfigError(ValueError)
```

`config` is the project's `lint` mapping. `rules()` returns
`(rule_id, default_severity)` tuples in the order of
`interface/data/LintRules.md`. `lint` returns `LintFinding`s.
`fixtures` is the project's constraint fixtures: a list of objects
with a `constraint` attribute (a string, or `None` when the fixture
names no constraint), such as `constraint-fixtures` `Fixture`s; only
that attribute is read. `None` means the same as `[]`.
