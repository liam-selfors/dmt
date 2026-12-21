---
id: P-API-FROM-MODEL
title: The Model Serves Its Own HTTP API
status: draft
owners: [dmt-core]
---

# The Model Serves Its Own HTTP API

## Purpose

A model says which of its tables are served over HTTP, and which routes
run the project's own Python functions. dmt generates a FastAPI app from
it, so tables, constraints and routes change together, while the rules
of the product stay in plain functions.

## Scope

In scope: the `api` section of a model file, its checks, the generated
app, table routes, bound routes, the current user, transactions and
concurrency on PostgreSQL, and DuckDB for development and tests. Out of
scope: sign-in, passwords, sessions, roles, serving on other platforms,
running a server process.

## Test project

A scenario's "project" is a fresh temporary directory holding exactly
the files a real dmt user would write; the model-file format is
`comp-model-schema`'s, summarized here because a scenario test sees only
this file, the glossary and the interfaces of the realizing components:

- `dmt_project.yml`: `name: shop`, `config-version: 1`.
- `profiles.yml`: profile `shop` with `target: dev` and the output
  `dev: {type: duckdb, path: <absolute project dir>/dev.duckdb, schema: main}`.
  A postgres output is `{type: postgres, dsn: <DMT_TEST_POSTGRES_DSN>,
  schema: <a fresh schema name>}`; a scenario that needs it is skipped
  when that environment variable is unset, and drops its schema
  afterwards.
- `models/shop.yml`: `version: 1` and the entities
  - `app_user`: `user_id` bigint primary key; `handle` string(40), not
    null, unique; `email` string(320), not null, `classification: pii`;
    `is_operator` boolean, not null.
  - `category`: `code` string(20) primary key; `name` string(100), not
    null.
  - `product`: `product_id` bigint primary key; `slug` string(80), not
    null, unique; `name` string(200), not null; `category` string(20),
    not null, `references: "ref('category')"`; `stock` integer, not null.
  - `price_reading`: `product_id` bigint, not null,
    `references: "ref('product')"`; `reading_date` date, not null;
    `price` decimal(10,0), not null; primary key both of
    `product_id` and `reading_date`.
  - `orders`: `user_id` bigint, not null, `references: "ref('app_user')"`;
    `product_id` bigint, not null, `references: "ref('product')"`;
    `ordered_on` date, not null; primary key both of `user_id` and
    `product_id`.
- `models/api.yml`: `version: 1` and

  ```yaml
  api:
    current_user: {entity: "ref('app_user')"}
    not_found: {app_user: unknown_user}
    resources:
      - entity: ref('product')
        path: /products
        key: slug
        columns: [slug, name, category]
        access: public
        operations: {list: {filters: [category], sort: [slug]}, get: {}}
      - entity: ref('category')
        path: /categories
        access: public
        operations: {list: {}}
      - entity: ref('price_reading')
        path: "/products/{product.slug}/prices"
        columns: [price, reading_date]
        access: public
        operations: {list: {sort: [-reading_date]}}
      - entity: ref('app_user')
        path: /users
        key: handle
        access: public
        operations: {get: {}}
    routes:
      - name: order_product
        method: post
        path: "/products/{product.slug}/orders"
        handler: "shop_rules:order_product"
        lock: ref('orders')
        response: Order
        status: 201
        refusals: {sold_out: 409, already_ordered: 409, too_many: 409}
      - name: clear_out
        method: post
        path: "/products/{product.slug}/clear-out"
        handler: "shop_rules:clear_out"
        guard: "shop_rules:is_operator"
        lock: ref('orders')
        response: Stock
      - name: move_product
        method: post
        path: "/products/{product.slug}/category"
        handler: "shop_rules:move_product"
        guard: "shop_rules:is_operator"
        body: Move
      - name: me
        method: get
        path: /me
        handler: "shop_rules:me"
        access: public
        response: Me
      - name: restock
        method: post
        path: "/products/{product.slug}/stock"
        handler: "shop_rules:restock"
        guard: "shop_rules:is_operator"
        body: Restock
        response: Stock
    shapes:
      Order: {user: string, product: string, ordered_on: date}
      Restock: {amount: {type: integer, min: 1, max: 100}}
      Stock: {product: string, stock: integer}
      Move: {category: string(20)}
      Me: {handle: {type: string, nullable: true}}
  ```

- `shop_rules.py`, in a directory on `sys.path`: `is_operator(user)`
  returns `user["is_operator"]`. `order_product(ctx)` counts the
  product's rows in `orders`, raises `ctx.refuse("already_ordered")`
  when the user has one and an exception of its own class whose `code`
  is `"sold_out"` when the count has reached the product's `stock`,
  raises `ctx.refuse("too_many")` when the user's orders of products in
  this product's category, counted with one query that joins `orders` and
  `product`, have reached the `orders` of that category's mapping in
  `ctx.settings["limits"]`, and otherwise inserts an order dated
  `ctx.today()` and returns the `Order`. `restock(ctx)` adds the amount to `stock` and returns the
  `Stock`. `clear_out(ctx)` deletes the product's orders, sets its
  `stock` to 0 and returns the `Stock`. `move_product(ctx)` sets the
  product's `category` to the one in the body without looking it up and
  returns `None`. `me(ctx)` returns the user's handle, or `None` as the
  handle when `ctx.user` is `None`.
- A command written `dmt <verb> <args>` is run by calling the `main` of
  the realizing component that owns the verb with
  `["<verb>", <args>..., "--project-dir", <dir>, "--profiles-dir", <dir>]`;
  its exit code is the return value, and its output is what it writes to
  stdout and stderr.
- "The app" is the result of `create_app` in the module `app` of the
  package that `dmt export fastapi --out <dir>/shop_api` wrote, after
  `dmt apply`, called with the target's database as a SQLAlchemy URL, a
  `current_user` dependency that returns the integer in the `X-User`
  request header or `None`, the settings `{"limits": [{"category":
  "book", "orders": 1}, {"category": "record", "orders": 2}]}`, and a
  fixed clock. Requests go through
  FastAPI's `TestClient`. The tables hold operator 1 `ada`, user 2 `bo`,
  the categories `book` and `record`, the products `atlas` (book, stock
  1), `blue` (record, stock 5) and `comet` (book, stock 5), and two
  price readings of `atlas`.

## Capability scenarios

### CS-API-001
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app
When GET /products, /products?category=record, /products?limit=1&offset=1,
  /products/atlas, /products/atlas/prices, /products/none,
  /products/none/prices and /categories are requested without a user
Then the first lists atlas, blue and comet with exactly the keys slug,
  name and category, the second and third list only blue, the fourth is atlas,
  the fifth lists the two readings, newest first, with prices as JSON
  numbers, the next two are 404 {"error": "unknown_product"}, and the
  last lists book and record
```

### CS-API-002
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app
When GET /users/bo and GET /users/nobody are requested
Then the first is 200 with user_id, handle and is_operator and without
  email, which is classified pii and not listed, and the second is 404
  {"error": "unknown_user"}
```

### CS-API-003
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app
When POST /products/atlas/orders is sent without a user, then as user 2,
  then as user 2 again, then as user 1, and POST /products/none/orders
  as user 2
Then the answers are 401 not_signed_in, 201 with user "bo", product
  "atlas" and the clock's date, 409 already_ordered, 409 sold_out and
  404 unknown_product, and the orders table holds one row
```

### CS-API-004
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app
When POST /products/blue/stock is sent as user 2 with {"amount": 2}, as
  user 1 with {"amount": 0}, as user 1 with {"amount": 2, "stock": 9}
  and as user 1 with {"amount": 2}
Then the answers are 403 forbidden, 422 invalid_field, 422 invalid_field
  and 200 with stock 7, and each 422 has a detail list that names the
  field at fault
```

### CS-API-005
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given a postgres target and the app, with ten more users
When all ten send POST /products/atlas/orders at the same time
Then exactly one answer is 201, the other nine are 409 sold_out, and the
  orders table holds one row
```

### CS-API-006
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given a postgres target, the app created with lock_timeout 0.5, and a
  second database session that holds a SHARE ROW EXCLUSIVE lock on
  orders in an open transaction
When user 2 sends POST /products/blue/orders, then GET /products is
  requested, then the second session rolls back and user 2 sends the
  order again
Then the answers are 503 {"error": "busy"}, 200 and 201
```

### CS-API-007
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app with
  an order_product that inserts its order and then raises ValueError
When user 2 sends POST /products/blue/orders
Then the answer is 500 {"error": "internal_error"} without the
  exception's message, and the orders table is empty
```

### CS-API-008
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given the duckdb project
When "dmt export fastapi --out <dir>/shop_api" runs, then the same
  command with --check, then "stock" is added to the product resource's
  columns and the command with --check runs again
Then the exit codes are 0, 0 and 1, the last output names models.py, and
  no file on disk changed after the first run
```

### CS-API-009
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given the duckdb project without shop_rules.py on sys.path
When "dmt compile" runs, then the product resource's columns name
  "colour" and "dmt compile" runs again, then instead current_user is
  removed from the api section and it runs again, then instead the
  app_user resource's key becomes email and it runs again
Then the first exits 0, and the other three exit 1 with an error at a
  line of models/api.yml, the second naming "colour", the third naming
  the order_product route and the fourth naming "email", which is
  classified and not listed in that resource's columns
```

### CS-API-010
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app
When user 2 sends POST /products/atlas/orders, then
  /products/comet/orders, then /products/blue/orders
Then the answers are 201, 409 too_many, because the settings allow one
  order of a book, and 201
```

### CS-API-011
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app, and an
  order of blue by user 2
When POST /products/blue/clear-out is sent as user 1, with a clear_out
  that raises ValueError after its two writes, and then with the usual one
Then the first answer is 500 and blue still has its order and stock 5,
  and the second is 200 with stock 0 and blue has no orders
```

### CS-API-012
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app
When POST /products/blue/category is sent as user 1 with
  {"category": "record"} and then with {"category": "none"}
Then the answers are 204, and 422 with the error "unknown_category" on
  postgres and "unknown_reference" on duckdb, and blue is still a record
```

### CS-API-013
Covers: P-API-FROM-MODEL
Kind: generated-test

```gherkin
Given, for each of a duckdb target and a postgres target, the app
When GET /me is requested without a user, as user 2 and as user 99, who
  has no row, and user 99 sends POST /products/blue/orders
Then the answers are 200 with handle null, 200 with handle "bo", 200 with
  handle null and 401 not_signed_in
```

## Change log

- Initial draft (D11, #32).
