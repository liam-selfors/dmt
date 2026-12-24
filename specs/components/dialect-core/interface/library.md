# Library

```
resolve_enforcement(node: Node, capabilities: Capabilities, *, strict: bool = False) -> ResolvedEnforcement
accepted_value_checks(node: Node, *, literal=sql_string, quote=None) -> list
sql_string(value: str) -> str
align_names(manifest: Manifest, catalog: Manifest, dialect) -> tuple[Manifest, dialect]
class Capabilities
class ResolvedEnforcement
class BaseDialect
class EnforcementError(ValueError)
class UnsupportedOperation(ValueError)
```

`Capabilities` and `ResolvedEnforcement` are dataclasses with the fields
of their data documents. `BaseDialect(*, quoting: bool = False)`
implements `interface/data/DialectProtocol.md` for ANSI SQL; `quoting`
is the project's `quoting.identifier`. `Node` is `manifest-types`'.
`align_names` is R-DCORE-016; `Manifest` is `manifest-types`'.
