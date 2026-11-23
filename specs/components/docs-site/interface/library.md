# Library

```
generate(manifest: Manifest, out_dir: str, *, plan: dict = None, dbt_links: dict = None, title: str = None, repo_root: str = None) -> list
```

`generate` returns the written file paths, sorted. `plan` and
`dbt_links` are as `erd-graph` `build_graph` takes them.
The page's own JavaScript is the asset `static/page.js`
(`interface/assets/page.js.md`), read from
`gen/docs-site/static/page.js` beside this module.
