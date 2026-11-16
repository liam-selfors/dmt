# Library

```
generate(manifest: Manifest, out_dir: str, *, plan: dict = None, dbt_links: dict = None, title: str = None, repo_root: str = None) -> list
page_script() -> str
```

`generate` returns the written file paths, sorted. `plan` and
`dbt_links` are as `erd-graph` `build_graph` takes them.
`page_script()` returns the docs page's own JavaScript.
