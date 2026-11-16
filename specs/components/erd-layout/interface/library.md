# Library

```
layout(graph: dict, *, direction: str = "LR", column_mode: str = "keys") -> dict
node_size(node: dict, column_mode: str) -> tuple
```

`direction` is `LR` (layers left to right) or `TB` (top to bottom);
`column_mode` is `all`, `keys` (pk, fk or unique columns) or `none`.
`node_size` returns `(width, height)`. The result is a `Layout` dict.
