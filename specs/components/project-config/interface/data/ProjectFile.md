# `dmt_project.yml`

The normative format of a project's `dmt_project.yml`.

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `name` | name | required | The project's package name. |
| `version` | string | `"0.1.0"` | The project's own version. |
| `config-version` | integer | required, MUST be `1` | |
| `profile` | string | the project `name` | Profile to read from `profiles.yml`. |
| `model-paths` | list of path | `["models"]` | Directories scanned for model files. |
| `fixture-paths` | list of path | `["fixtures"]` | Directories scanned for constraint fixture files (`constraint-fixtures`). |
| `target-path` | path | `"target"` | Artifact directory. |
| `packages-install-path` | path | `"dmt_packages"` | Where `dmt deps` installs packages. |
| `vars` | mapping | `{}` | Values for `var()`. |
| `defaults` | mapping | see below | Project-wide defaults. |
| `models` | mapping | `{}` | Folder-scoped config, see below. |
| `lint` | mapping | `{}` | Lint rule configuration (`model-linter`). |
| `quoting` | mapping | `{identifier: false}` | `true` quotes every identifier on every target. |
| `on-apply-start` | list of SQL string | `[]` | Run before an apply's first step. |
| `on-apply-end` | list of SQL string | `[]` | Run after an apply's last step, only if every step succeeded. |
| `postgres` | mapping | `{}` | PostgreSQL-only settings: `extensions`, a list of extension names or `{name, schema}` mappings that the project needs (D18). |

`defaults` keys: `schema` (default: the target's `schema`), `enforcement`
(default `auto`), `strict_constraints` (default `false`; when `true`, a
constraint whose resolved enforcement mode on the target is `test` fails
compile instead), `audit_schema` (default: the target's `schema`),
`constraint_validation` (`immediate`, the default, or `deferred`; with
`deferred`, a check or foreign key added to an existing table on a
platform that supports it is added unvalidated and validated after the
apply's transaction commits, see `migration-planner` and
`deploy-executor`).

`models` mirrors dbt's folder-scoped configuration: nested mappings keyed
first by package name, then by sub-directory names under a model path;
a key starting with `+` is a config value applied to every entity in that
directory and below. Supported config keys: `+schema`, `+tags` (appended,
not replaced), `+subject_area`, `+owner`, `+enabled`, `+enforcement`,
`+meta` (merged). An entity's own key always wins over folder config;
deeper folders win over shallower ones.
