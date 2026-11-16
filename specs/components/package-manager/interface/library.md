# Library

```
read_packages(project: ProjectConfig) -> list
install(project: ProjectConfig, *, upgrade: bool = False, repo_root: str = None) -> list
clean(project: ProjectConfig) -> None
class PackageError(Exception)
```

`read_packages` returns a list of `PackageSpec` (empty when the project
has no `packages.yml`); `install` returns the `InstalledPackage` list in
installation order. `ProjectConfig` is `project-config`'s.
