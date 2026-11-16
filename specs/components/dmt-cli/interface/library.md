# Library

```
main(argv: list, *, tool_root: str = None) -> int
verbs() -> list
```

`verbs()` returns `(verb, component slug, description)` tuples in the
order of `interface/data/Verbs.md`. `tool_root` defaults to the parent of
the nearest `gen` directory above this module's file.
