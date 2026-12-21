# Library

```
api_to_dict(api: Api) -> dict
api_from_dict(d: dict) -> Api
class ApiFormatError(ValueError)
```

`Api`, `Endpoint`, `Lookup`, `Shape` and `Field` are mutable dataclasses
(`eq=True`) with the fields of their data documents, in that order, built
by keyword. A field whose document gives a default takes it when it is
left out; list and mapping defaults are new objects. The mappings the
documents show inside them (`user`, `missing`, `sort` items, `response`,
`refusals`, `columns` items of a lookup) are plain dicts.
