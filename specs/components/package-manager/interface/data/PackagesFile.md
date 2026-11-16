# `packages.yml` and `package-lock.yml`

```yaml
packages:
  - local: <path relative to the project>
  - git: <url>
    revision: <tag, branch or commit>
    subdirectory: <optional path>
```

`dmt deps` installs each into `<packages-install-path>/<package name>`
and writes `package-lock.yml` with each git package's resolved commit.

`package-lock.yml`:

```yaml
packages_sha256: <hex SHA-256 of packages.yml's bytes>
packages:
  - git: <url>
    revision: <as declared>
    subdirectory: <as declared, or null>
    commit: <40-hex commit>
```
