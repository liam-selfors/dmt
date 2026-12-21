# Model file (format version 1)

The YAML format of a model file, the user-authored contract of dmt. This document and its siblings in this directory are the normative definition of that format.

## Top level

A model file is one YAML mapping with these keys, all optional except
`version`:

| Key | Type | Meaning |
| --- | --- | --- |
| `version` | integer | Format version. MUST be `1`. |
| `entities` | list of Entity | Tables the project deploys. |
| `domains` | list of Domain | Reusable column definitions. |
| `templates` | list of Template | Reusable column lists. |
| `sources` | list of Source | External tables the project references. |
| `api` | Api | The HTTP API that serves the tables. |

Any other top-level key is an error. A file whose top level is not a
mapping, or is empty, is an error.

## Names

An entity, column, domain, template, source, source table or constraint
`name` matches `^[A-Za-z_][A-Za-z0-9_$]*$` and is at most 128
characters. dmt preserves the case the user wrote and never quotes
unless the target's quoting policy says so (the project's `quoting` config).
Names are compared case-insensitively for uniqueness: two entities in the
same package and schema, or two columns of one entity, whose names differ
only in case are a compile error.

## Ref expressions

A `references` value is one of:

- `ref('<entity>')` — an entity of the same package;
- `ref('<package>', '<entity>')` — an entity of an installed package;
- `source('<source>', '<table>')` — a source table.

Quotes may be single or double. Anything else is an error. A ref that
names an entity with `enabled: false` is an error.
