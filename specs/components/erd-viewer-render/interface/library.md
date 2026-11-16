# Library

```
script() -> str
stylesheet() -> str
```

`script()` returns JavaScript that, when evaluated (in a browser or in
`node` via `vm.runInThisContext`), sets `globalThis.DMT.render` and
`globalThis.DMT.createViewer` without replacing other members of an
existing `globalThis.DMT`. `stylesheet()` returns CSS for the classes of
`interface/data/ViewerApi.md`.
