# `profiles.yml`

Searched in this order, first hit wins: the `--profiles-dir` flag,
`VAR-DMT-PROFILES-DIR`, the project directory, `~/.dmt/`, `~/.dbt/`. The
shape is dbt's:

```yaml
<profile>:
  target: <default target name>
  outputs:
    <target name>:
      type: <adapter type>
      schema: <default schema>
      threads: <integer, default 4>
      # adapter-specific connection keys
```

The selected target is the `--target` flag, else `VAR-DMT-TARGET`, else
the profile's `target`.
