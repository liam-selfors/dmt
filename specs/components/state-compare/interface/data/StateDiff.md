# `StateDiff`

A frozen dataclass, fields in this order, each a sorted tuple of unique ids:

```json
{"new": ["entity.s.a"], "modified": ["entity.s.b"], "removed": ["entity.s.c"],
 "unchanged": ["entity.s.d"]}
```
