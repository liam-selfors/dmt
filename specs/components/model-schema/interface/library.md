# Library

```
validate(data) -> list
json_schema() -> dict
```

`validate` takes the `data` of a `RawDocument` (any Python value) and
returns a list of `SchemaIssue`; an empty list means valid. `json_schema`
returns a new dict each call.
