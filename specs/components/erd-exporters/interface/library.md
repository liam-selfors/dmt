# Library

```
export(graph: dict, fmt: str, *, column_mode: str = "all") -> str
formats() -> list
```

`fmt` is one of `formats()`: `["dbml", "dot", "mermaid", "plantuml",
"svg"]`; any other raises `ValueError`. Dropped nodes (`change`
`dropped`) are omitted from every format.
