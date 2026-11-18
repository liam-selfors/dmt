# Library

```
export(graph: dict, fmt: str, *, column_mode: str = "all", layout: dict = None, repo_root: str = None) -> str
formats() -> list
```

`fmt` is one of `formats()`: `["dbml", "dot", "mermaid", "plantuml",
"svg"]`; any other raises `ValueError`. Dropped nodes (`change`
`dropped`) are omitted from every format.

`layout` is a value shaped as `erd-layout`'s `layout()` returns it
(`positions` with `x`, `y`, `w`, `h` per node id; `routes` per edge id;
`width`; `height`). Only `svg` uses it. When `fmt` is `svg` and `layout`
is `None`, `export` loads `erd-layout` by Dependency loading from
`repo_root` and calls its `layout(graph, column_mode=column_mode)`.
