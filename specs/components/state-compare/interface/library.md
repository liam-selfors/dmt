# Library

```
compare(current: Manifest, previous: Manifest, *, repo_root: str = None) -> StateDiff
load_state(state_dir: str, *, repo_root: str = None) -> Manifest
```

`load_state` reads `<state_dir>/manifest.json` with `manifest-types`'
`read_manifest`, letting its `ManifestFormatError` propagate.
