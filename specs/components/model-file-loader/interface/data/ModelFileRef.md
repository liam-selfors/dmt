# `ModelFileRef`

A frozen dataclass, fields in this order:

```json
{"package": "shop", "path": "/abs/proj/models/finance/ledger.yml",
 "rel_path": "models/finance/ledger.yml", "model_path": "models",
 "rel_dir": "finance"}
```

`rel_path` is relative to the declaring package's root directory, `/`
separated. `rel_dir` is the file's directory relative to its model path
(`""` at the top).
