# Library

```
parse_type(text: str) -> LogicalType
format_type(t: LogicalType) -> str
classify_change(old: LogicalType, new: LogicalType) -> str
fk_compatible(child: LogicalType, parent: LogicalType) -> bool
class TypeParseError(ValueError)
```

`LogicalType` is a frozen dataclass (hashable, compared by value) with
the fields of its data document, in that order, built by keyword; fields
not meaningful for a type are `None`. `classify_change` returns one of
the strings `"identical"`, `"widening"`, `"narrowing"`,
`"incompatible"`. `TypeParseError`'s message contains the offending text.
