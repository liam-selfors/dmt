# Library

```
load_project(project_dir: str, *, cli_vars: dict = None) -> ProjectConfig
find_profiles_dir(project_dir: str, *, profiles_dir: str = None) -> str
load_target(project: ProjectConfig, *, profiles_dir: str = None, target: str = None, repo_root: str = None) -> TargetConfig
render_text(text: str, *, project: ProjectConfig = None, target: TargetConfig = None, source_name: str = "<string>") -> str
folder_config(project: ProjectConfig, package: str, rel_dir: str) -> dict
class ConfigError(Exception)
```

`ConfigError` has attributes `path` (str or `None`) and `message`; its
`str()` is `"<path>: <message>"`, or `message` alone when `path` is
`None`. `find_profiles_dir` returns `None` when no candidate directory
holds a `profiles.yml`.
