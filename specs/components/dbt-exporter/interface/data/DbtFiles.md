# Exported files

`sources/<schema>.yml` for each schema holding entities (sorted):

```yaml
version: 2
sources:
  - name: <schema>
    schema: <schema>
    database: <database>        # only when set
    tables:
      - name: <entity>
        description: <text>     # only when non-empty
        tags: [...]             # only when non-empty
        meta: {dmt: {unique_id: ..., owner: ..., subject_area: ...}}  # owner, subject_area only when set
        data_tests: [...]       # table-level, only when non-empty
        columns:
          - name: <column>
            description: <text> # only when non-empty
            data_type: <dialect.render_type(type)>
            meta: {dmt: {classification: ...}}   # only when set
            data_tests: [...]   # only when non-empty
```

Column tests, in this order: `not_null` (non-nullable column);
`unique` (the only column of the primary key or of a unique key);
`relationships: {arguments: {to: "source('<schema>', '<entity>')",
field: <col>}}` for a single-column foreign key to another entity;
`accepted_values: {arguments: {values: [...]}}`. Table tests:
`dbt_utils.unique_combination_of_columns: {arguments:
{combination_of_columns: [...]}}` for each multi-column primary or unique
key (only when `dbt_utils`).

With `contracts`: `models/<schema>/_contracts.yml` (`version: 2`,
`models:` one entry per entity named `stg_<entity>` with `config:
{contract: {enforced: true}, materialized: view}` and columns with
`name`, `data_type`, and `constraints` (`not_null`; `primary_key` on a
single-column key; `check` with `expression` for checks of that
column), each constraint mapping also carrying `warn_unsupported: false`
because dbt does not apply constraints to views) and
`models/<schema>/stg_<entity>.sql` containing exactly
`select\n    <col>,\n    ...\nfrom {{ source('<schema>', '<entity>') }}\n`.
