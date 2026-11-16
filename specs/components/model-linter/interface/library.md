# Library

```
lint(manifest: Manifest, config: dict = None) -> list
rules() -> list
class LintConfigError(ValueError)
```

`config` is the project's `lint` mapping. `rules()` returns
`(rule_id, default_severity)` tuples in the order of
`interface/data/LintRules.md`. `lint` returns `LintFinding`s.
