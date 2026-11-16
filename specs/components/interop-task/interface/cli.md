# CLI

```
dmt import warehouse [common] --schema S [--schema S ...] --out DIR [--overwrite] [--fold-case lower|preserve] [--no-constraint-names]
dmt import ddl [common] --dialect TYPE --out DIR [--default-schema S] [--overwrite] FILE [FILE ...]
dmt dbt export [common] --out DIR [--contracts] [--no-dbt-utils] [--overwrite]
dmt dbt lineage [common] --dbt-manifest FILE
```

`[common]` is `compile-task`'s; `import ddl` needs no target.
