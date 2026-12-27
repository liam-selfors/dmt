# Model file format

A model file is a YAML file under one of the project's `model-paths`.
This page is a guide to format version 1. The normative definition is
in [`specs/components/model-schema/interface/data/`](../specs/components/model-schema/interface/data/),
and `dmt schema` prints the JSON Schema that editors can use for
completion and checking.

```yaml
version: 1
entities:
  - name: customer
    description: A person who places orders.
    columns:
      - {name: id, type: bigint, primary_key: true}
      - {name: email, type: string(200), nullable: false, unique: true}
      - {name: tier, type: string(10), accepted_values: [free, pro]}
      - {name: created_at, type: timestamp_tz, nullable: false, default: current_timestamp}
  - name: orders
    columns:
      - {name: id, type: bigint, identity: true, primary_key: true}
      - {name: customer_id, type: bigint, nullable: false, references: "ref('customer')"}
      - {name: amount, type: "decimal(10,2)", nullable: false, default: 0}
    checks:
      - {name: ck_orders_amount, expression: "amount >= 0"}
    indexes:
      - {name: ix_orders_customer, columns: [customer_id]}
```

## Top level

| Key | Meaning |
| --- | --- |
| `version` | Required, and must be `1`. |
| `entities` | Tables the project deploys. |
| `domains` | Reusable column definitions. |
| `templates` | Reusable lists of columns. |
| `sources` | Tables that exist already and that the model refers to, but never deploys. |
| `api` | An HTTP API over the tables (experimental, see `dmt export fastapi`). |

Any other key is an error. Names (of entities, columns, domains,
templates, sources and constraints) match `^[A-Za-z_][A-Za-z0-9_$]*$`
and are at most 128 characters. dmt keeps the case you write. Two names
that differ only in case are an error where they would collide: two
entities in one schema, or two columns of one entity.

## Entities

| Key | Default | Meaning |
| --- | --- | --- |
| `name` | required | Table name. |
| `schema` | the project's default schema | Schema to deploy into. |
| `description` | `""` | Table comment. |
| `columns` | required | List of columns, see below. |
| `primary_key` | `[]` | Column names. `primary_key: true` on a single column means the same thing; don't use both forms in one entity. |
| `unique_keys` | `[]` | `{name, columns}` each. |
| `foreign_keys` | `[]` | See [Foreign keys](#foreign-keys). |
| `checks` | `[]` | `{name, expression, enforcement}` each. |
| `indexes` | `[]` | `{name, columns, unique}` each, plus `postgres: {method, opclass}` on PostgreSQL. |
| `templates` | `[]` | Templates whose columns are appended after `columns`. |
| `grants` | `[]` | `{privilege, to}` each: `select`, `insert`, `update`, `delete` or `all`, to a list of roles. |
| `renamed_from` | none | The table's previous name, so the plan renames it instead of dropping and creating it. |
| `physical` | `{}` | Platform options, keyed by adapter type (for example `snowflake: {cluster_by: [...]}`). Only the options for the target's adapter are checked. |
| `enabled` | `true` | `false` leaves the entity out entirely. |
| `subject_area`, `tags`, `owner`, `meta` | none | Documentation and selection: `tag:` selects by tag, the ERD groups by subject area, and `meta` is copied to the manifest and dbt export as written. |

## Columns

| Key | Default | Meaning |
| --- | --- | --- |
| `name` | required | |
| `type` | — | A logical type, see below. Exactly one of `type` and `domain` is required. |
| `domain` | — | Use a domain's definition. Keys set on the column override it. |
| `nullable` | `true` (`false` for a primary key column) | |
| `default` | none | A literal (`0`, `0.10`, `true`, `"'new'"`), `current_timestamp`, `current_date`, or `{sql: "..."}` for raw SQL as the database prints it. |
| `identity` | `false` | Generated integer key, on `smallint`, `integer` or `bigint` only. |
| `primary_key`, `unique` | `false` | Shorthands for a one-column key. |
| `references` | none | Shorthand for a one-column foreign key to the referenced entity's primary key. |
| `accepted_values` | none | Allowed values. It becomes a check where the platform has checks, else an integrity test. |
| `description` | `""` | Column comment. |
| `classification` | none | `public`, `internal`, `confidential`, `restricted` or `pii`. |
| `renamed_from` | none | The column's previous name. |
| `tags`, `meta` | none | As for entities. |

Text defaults are SQL literals, so the quotes are part of the value:
`default: "'new'"` gives `DEFAULT 'new'`. YAML reads `yes`, `no`, `on`
and `off` as booleans, so quote them when you mean text. A number with a
leading zero, such as `010`, is refused.

### Types

`string`, `string(n)`, `char(n)`, `smallint`, `integer`, `bigint`,
`decimal(p,s)`, `float32`, `float64`, `boolean`, `date`, `time`,
`timestamp`, `timestamp_tz`, `binary`, `binary(n)`, `json`, `uuid`,
`geography`, `array<T>` and `struct<name: T, ...>`.

Each dialect maps these to its own types, and a type change is planned
as a widening (`safe`) or a narrowing (`destructive`). Quote a type that
contains a comma in flow style: `type: "decimal(10,2)"`.

## Foreign keys

```yaml
foreign_keys:
  - name: fk_orders_customer
    columns: [customer_id]
    references: ref('customer')
    referenced_columns: [id]     # default: the referenced primary key
    on_delete: cascade           # no_action (default), restrict, cascade, set_null, set_default
```

`references` is `ref('<entity>')`, `ref('<package>', '<entity>')` for an
entity of an installed package, or `source('<source>', '<table>')`.
`referenced_columns` must be the referenced primary key or one of its
unique keys. `cardinality` (`many_to_one` or `one_to_one`) and
`optional` only change the ERD and the dbt export.

## Enforcement

Keys, foreign keys and checks take `enforcement`:

- `auto` (default): native where the platform enforces it, otherwise
  whatever the platform's default is (see the
  [constraint matrix](constraint-matrix.md));
- `native`: the database enforces it;
- `informational`: declared to the database but not enforced
  (Snowflake's `NOT ENFORCED`);
- `test`: not declared; `dmt test` checks it with a query.

A primary or unique key takes `enforcement` in its long form:
`primary_key: {columns: [id], enforcement: test}`.

## Domains and templates

```yaml
domains:
  - name: money
    type: "decimal(12,2)"
    nullable: false
    checks: ["{column} >= 0"]
templates:
  - name: audited
    columns:
      - {name: created_at, type: timestamp_tz, nullable: false, default: current_timestamp}
entities:
  - name: invoice
    templates: [audited]
    columns:
      - {name: id, type: bigint, primary_key: true}
      - {name: total, domain: money}
```

A domain's `checks` become checks on each entity that uses it, with
`{column}` replaced by the column's name. A template's columns are
appended after the entity's own columns.

## Sources

```yaml
sources:
  - name: crm
    schema: crm
    tables:
      - name: account
        columns: [{name: id, type: bigint}]
        primary_key: [id]
```

A source table is never created, changed or tested for its own
constraints. Entities can reference it with `source('crm', 'account')`.
