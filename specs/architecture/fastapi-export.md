---
id: arch-fastapi-export
title: FastAPI Export
status: draft
owners: [dmt-core]
---

# FastAPI Export

## Purpose

The design of `D11`: what a model's `api` section says, what the
generated app does with a request, which components produce it, and the
order they are built in. Until the components exist this document is the
reference; each part then moves into the interface of the component that
owns it (`D2`), and this document keeps the component list.

## The api section

```yaml
version: 1
api:
  title: Shop
  current_user: {entity: "ref('app_user')"}
  not_found: {app_user: unknown_user}

  resources:
    - entity: ref('product')
      path: /products
      key: slug
      columns: [slug, name, kind, price]
      access: public
      operations:
        list: {filters: [kind], sort: [slug], page_size: 50}
        get: {}
        create: {columns: [slug, name, kind, price], access: signed_in,
                 guard: "shop_server.auth:is_operator"}
    - entity: ref('price_reading')
      path: "/products/{product.slug}/prices"
      columns: [price, reading_date]
      access: public
      operations:
        list: {sort: [-reading_date]}

  routes:
    - name: order_product
      method: post
      path: "/products/{product.slug}/orders"
      handler: "shop_server.orders:order_product"
      lock: ref('orders')
      body: NewOrder
      response: Order
      status: 201
      refusals: {sold_out: 409, too_many: 409}
    - name: best_sellers
      method: get
      path: /best-sellers
      handler: "shop_server.orders:best_sellers"
      access: public
      response: [BestSeller]

  shapes:
    NewOrder:
      quantity: {type: integer, min: 1, max: 100}
      note: {type: string(200), nullable: true, required: false}
    Order: {order_id: bigint, product: {column: product.slug}, quantity: integer}
    BestSeller: {product: string, orders: integer}
```

### Top level

| Key | Default | Meaning |
| --- | --- | --- |
| `title` | the project name | Title of the app. |
| `current_user` | none | The entity a signed-in user is a row of. Its primary key is one column, whose value the `current_user` dependency returns. Required when any route is not public. |
| `not_found` | `{}` | Entity name to refusal code for a missing row, whether a path names it (404) or a foreign key does (422). The default code is `unknown_<entity>`. |
| `max_body_bytes` | `1048576` | A larger request body is refused. |
| `resources`, `routes` | `[]` | Table routes and bound routes. |
| `shapes` | `{}` | Named request and response objects. A shape name starts with an upper-case letter, which no logical type does. |

### Resource

| Key | Default | Meaning |
| --- | --- | --- |
| `entity` | required | A ref to an entity, never a source table. |
| `path` | required | The list path. |
| `key` | the primary key | The column or columns, together a primary or unique key, that name one row. The item path is `path` plus one segment for each. |
| `columns` | every unclassified column | Columns returned, in order. |
| `access` | `signed_in` | `public`, `signed_in` or, with `owner`, `owner`. An operation may override it. |
| `guard` | none | Import path of a function that takes the user's row and returns whether to go on. Only on a route that needs a user. An operation may override it. |
| `owner` | none | The column that holds the key of the user a row belongs to. With `access: owner`, another user's row is a 404, and a created row gets the current user. |
| `operations` | required | Any of `list`, `get`, `create`, `update`, `delete`. |

`list` takes `filters` (columns compared for equality through a query
parameter of the same name), `sort` (columns, `-` for descending,
default the key) and `page_size` (default 50). Its answer is a JSON
list; `limit` (1 to 200, default `page_size`) and `offset` page it, and
the primary key always ends the sort so that pages don't overlap.
`create` and `update` take `columns`, required: the columns a request
may set. `create` takes `conflict`, the code for a unique key violation,
default `<entity>_exists`.

### Paths

`{<entity>.<column>}` names a row of that entity by a column that is
its primary key or a unique key by itself. The app looks the row up
before the route's own work and answers 404 when there is none. In a
resource path, the listed entity must have exactly one foreign key to
the named entity, and only rows that reference the looked-up row are
listed. A path names an entity at most once.

### Route

| Key | Default | Meaning |
| --- | --- | --- |
| `name` | required | A Python identifier, unique in the app; the operation id. |
| `method`, `path` | required | `get`, `post`, `put`, `patch` or `delete`. |
| `handler` | required | `<module>:<function>`. |
| `access`, `guard` | as a resource | Without `owner`. |
| `lock` | none | An entity whose table is locked against other writers. Not allowed on `get`. |
| `body` | none | A shape. Not allowed on `get`. Without it a request body is ignored. |
| `query` | `{}` | Query parameters: name to field. |
| `response` | none | A shape, or a one-item list of a shape. Without it a success is 204. |
| `status` | `200` | Status of a success with a response. |
| `refusals` | `{}` | Refusal code to a status from 400 to 499. |

### Field

A logical type or shape name, a one-item list of either, or a mapping
with exactly one of `type` and `column` (`<entity>.<column>`, which
borrows the column's type, nullability and accepted values), and
`nullable` (false), `required` (true), `accepted_values`, `min`, `max`.

### What compile refuses

Unknown entities, columns, shapes and keys; a type with no JSON form
(`binary`, `geography`, `array`, `struct`); two routes with the same
method and path shape; a parameter name used twice, or a filter named
`limit` or `offset`; an import path that is not
`<dotted module>:<identifier>`; a route that needs a user without
`current_user`, and a guard on a public one; a filter or sort on a
column that is not returned, which would reveal it; a classified column
(`pii`, `restricted` or `confidential`) as a resource `key` that the
resource does not list in `columns`, or in a path when no resource of its
entity lists it, because 200 against 404 reveals whether a value exists;
a writable identity
or owner column; and a `create` that can never succeed because a
required column with no default is not writable. Handlers are not
imported.

## The generated package

`dmt export fastapi --out DIR` writes the directory `DIR`, which is the
package: `__init__.py`, `app.py`, `models.py` (Pydantic), `tables.py`
(SQLAlchemy `Table`s), `resources.py`, `routes.py` and `runtime.py`.
Imports inside it are relative, so its name is the directory's name.
Every file starts with a fixed "generated by dmt" line. A file with that
line that is no longer part of the output is reported by `--check` and
removed by a write; other files in `DIR` are left alone.

`tables.py` follows the DDL dmt deploys for the selected target: names
as the target stores them (folded unless `quoting.identifier` is true),
schemas, types and keys. It never creates tables.

```
create_app(database_url, *, current_user=None, settings=None, clock=None,
           time_zone="UTC", lock_timeout=5.0, engine_options=None,
           docs=False) -> fastapi.FastAPI
```

`create_app` imports every handler and guard, and raises naming the
route when one is missing, not callable or `async`, or when a route
needs a user and `current_user` is `None`. It returns an ordinary
FastAPI app: sign-in routes, CORS and middleware are added to it by the
caller. `current_user` is a FastAPI dependency. It runs before the
route's transaction, with whatever connection it opens itself, and must
give that connection back before it returns.

## A request

1. A body above `max_body_bytes` is 413 `body_too_large`.
2. Without a user, a route that needs one is 401 `not_signed_in`.
3. Invalid path, query or body values, and unknown body fields, are 422
   `invalid_field`.
4. The transaction starts, and the route's `lock` is taken.
5. The user's row is read. A key with no row counts as no user: 401
   `not_signed_in` on a route that needs one, and `ctx.user` is `None` on
   a public one.
6. The guard is called; a false answer is 403 `forbidden`.
7. The rows the path names are read; a missing one is 404.
8. The table statement or the handler runs.
9. The result is checked against the declared response. A mismatch, an
   undeclared key included, is a 500.
10. The transaction commits, and only then is the response built.

Any error before step 10 rolls back. An error body is
`{"error": "<code>"}`; a 422 for an invalid request adds `detail`, a
list of `{loc, msg, type}` that never repeats the input.

| Situation | Status | Code |
| --- | --- | --- |
| Unique or primary key violation | 409 | the operation's `conflict`, else `conflict` |
| Foreign key violation, referenced row missing | 422 | the referenced entity's `not_found` code, such as `unknown_category`; `unknown_reference` when the constraint can't be identified |
| Foreign key violation, row still referenced | 409 | `in_use` |
| Check or not-null violation | 422 | `check_failed` |
| Value too long or out of range | 422 | `invalid_field` |
| Listed refusal | as listed | its code |
| Lock timeout, no free connection, last attempt failed | 503 | `busy` |
| Anything else | 500 | `internal_error`, logged with its route |

PostgreSQL gives an SQLSTATE and the constraint's schema and name, which
name the foreign key in the model. DuckDB gives neither, so its cases are
told apart by exception class and message, a missing referenced row is
`unknown_reference`, and an unrecognized constraint error is a 409
`conflict`. dmt declares foreign keys on DuckDB only where the model says
`enforcement: native`; without that a DuckDB app accepts a missing
reference, and `dmt test` finds it. The table applies to bound routes too, when a handler lets
the error through.

### Transactions

| Route | PostgreSQL | DuckDB |
| --- | --- | --- |
| `GET` | `REPEATABLE READ`, read-only | one snapshot transaction |
| writes, `lock` | `READ COMMITTED`; `SET LOCAL lock_timeout`, then `LOCK TABLE ... IN SHARE ROW EXCLUSIVE MODE` before any read | a lock held by the app, taken before the transaction starts |
| writes, no `lock` | `SERIALIZABLE` | one snapshot transaction |

SQLSTATE 40001 and 40P01, and DuckDB's write conflict, are retried from
step 4, three attempts in all. `READ COMMITTED` is what makes the lock
work: statements after the wait see what the previous holder committed.
Any number of routes may name the same `lock`, and a locked route may
write any tables.

### The context

A handler is called with one argument, `ctx`:

| Attribute | Value |
| --- | --- |
| `connection` | The SQLAlchemy `Connection` in the open transaction. The handler runs any queries it needs on it, over any tables, and does not commit, roll back or close it. |
| `tables` | The generated `Table`s, by entity name. |
| `path` | The rows the path names, by entity name; each a read-only mapping of every column. |
| `user` | The user's row, a read-only mapping, or `None` on a public route without a user. |
| `body`, `query` | Validated plain dicts. |
| `now()`, `today()` | The clock read at the call, in `time_zone`: an aware `datetime` and a `date`. |
| `settings` | The object the app factory was given, unchanged: any Python value, such as a mapping holding lists of mappings. |
| `refuse(code)` | An exception to raise for a refusal the route lists. |

It returns plain dicts and lists.

### JSON values

Integers, and decimals of scale 0, are numbers. Other decimals are
strings, so no digits are lost. A `timestamp_tz` is ISO 8601 in UTC, and
one without an offset is refused in a request.

## SQL safety

Generated code builds every statement with SQLAlchemy expressions.
Values are always bound parameters; identifiers come only from the
manifest, never from a request. Handlers get a connection whose `text()`
and expression APIs bind parameters too.

## Components

New:

| Component | Purpose | `depends_on` |
| --- | --- | --- |
| `api-types` | Data classes of a compiled API and their JSON form. | — |
| `api-compiler` | Resolves the `api` section against the compiled nodes and reports what compile refuses. | `api-types`, `model-schema`, `manifest-types`, `type-system` |
| `fastapi-models` | Text of `models.py` and `tables.py`. | `api-types`, `manifest-types`, `type-system`, `dialect-core` |
| `fastapi-runtime` | Text of `runtime.py`: transactions, locks, retries, the context, refusals and error mapping. The same for every project. | — |
| `fastapi-routes` | Text of `resources.py`, `routes.py` and `app.py`. | `api-types`, `manifest-types`, `fastapi-models`, `fastapi-runtime` |
| `fastapi-exporter` | Puts the files together, as `dbt-exporter` does. | `api-types`, `manifest-types`, `fastapi-models`, `fastapi-runtime`, `fastapi-routes`, `dialect-core` |
| `export-task` | The `export` verb: target check, writing, `--overwrite`, `--check`. | `compile-task`, `model-schema`, `dialect-registry`, `fastapi-exporter` |

Changed:

| Component | Change |
| --- | --- |
| `model-schema` | The `api` key and its interface document. |
| `manifest-types` | `Manifest.api`, omitted from JSON when `None`. |
| `model-compiler` | Calls `api-compiler` once the nodes are built and turns its issues into diagnostics; one new requirement. |
| `model-linter` | The `api-*` rules, in the second release. |
| `dmt-cli` | The `export` verb. |

`project-config`, `compile-task`, `state-compare`, the dialects and the
planner do not change, though most are rechecked because an interface
they read does. `requirements-dev.txt` and CI gain `fastapi`,
`sqlalchemy`, `duckdb-engine` and `httpx2`. The `fastapi` extra is
`fastapi`, `sqlalchemy` and `duckdb-engine`; an app on PostgreSQL adds
the `postgres` extra.

## Order of work

1. **Reads and bound routes.** `model-schema`, `manifest-types` and the
   test dependencies in one change; then `api-types`, `api-compiler`,
   `model-compiler`, `fastapi-runtime`, `fastapi-models`,
   `fastapi-routes`, `fastapi-exporter`, `export-task` and `dmt-cli`.
   Covers bound routes with the user, guards, locks, transactions, path
   rows and refusals, and the `list` and `get` operations with equality
   filters, fixed sorting, paging and nested lists. `model-schema`
   accepts the whole format from the start, and `api-compiler` refuses
   by name what is not built yet.
2. **Writes and ownership.** `create`, then `owner`, `update` (`PATCH`)
   and `delete`, the scenario that a `create` naming a missing
   referenced row gets that entity's code, and the lint rules
   `api-owner-fk`, `api-public-write` and `api-classified-column`.
3. **Later, as needed.** Checks as Pydantic validators, range filters,
   client-chosen sorting, keyset paging.

If the first release has to shrink, bound routes ship before `list` and
`get`, because a bound function can stand in for a table read.

## Change log

- Initial draft (D11, #32).
