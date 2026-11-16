# Library

```
discover(project: ProjectConfig, *, repo_root: str = None) -> list
load_file(ref: ModelFileRef, project: ProjectConfig, *, target: TargetConfig = None, repo_root: str = None) -> RawDocument
load_all(project: ProjectConfig, *, target: TargetConfig = None, repo_root: str = None) -> list
line_of(doc: RawDocument, pointer: str) -> int
class LoadError(Exception)
```

`discover` returns a list of `ModelFileRef`; `load_all` a list of
`RawDocument` in the same order. `ProjectConfig` and `TargetConfig` are
`project-config`'s. `LoadError` has attributes `path`, `line` (int or
`None`) and `message`; `str()` is `"<path>:<line>: <message>"` (`:<line>`
omitted when `None`). `line_of` returns `None` for an unknown pointer.
