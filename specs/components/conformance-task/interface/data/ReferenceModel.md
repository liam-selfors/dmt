# Reference model

Three entities in schema `<schema>`, package `dmt_conformance`:

- `cf_customer`: `id` bigint not null identity (primary key
  `pk_cf_customer`), `email` string(320) not null (unique key
  `uq_cf_customer_email`), `status` string(10) default `'new'`,
  `created_at` timestamp_tz, description `Conformance customers`.
- `cf_order`: `id` bigint not null (primary key `pk_cf_order`),
  `customer_id` bigint not null (foreign key `fk_cf_order_cf_customer` to
  `cf_customer.id`), `amount` decimal(12,2) (check `ck_cf_order_1`:
  `amount >= 0`, then check `ck_cf_order_2`:
  `amount is null or amount <= 1000000000`, a multi-clause check that
  catalogs store reworded), index `ix_cf_order_customer_id` on `customer_id`.
- `cf_note`: `id` integer not null (primary key `pk_cf_note`), `body`
  string.

Checks, in order: `deploy` (the plan applies), `introspect` (every
entity is in the catalog with its columns), `idempotent` (a second plan
has no steps), `valid_rows` (inserting one customer and one order for it
succeeds), `orphan` (inserting an order with `customer_id` 999999 is
rejected when the foreign key resolved to `native`; otherwise accepted
and then reported as a failing integrity test), `integrity_tests` (the
tests other than the orphan's foreign key pass), `cleanup`.

Failure reasons (the `<reason>` of `FAIL <check>: <reason>`; several
problems of one check are joined with `; `):

- `deploy`: the `message` of the first apply step whose status is
  `error`; when no step has one, `apply status <status>`.
- `introspect`: `<entity> missing from the catalog`, or
  `<entity> missing columns <c1>, <c2>` (entity names unqualified).
- `idempotent`: `second plan has <n> steps: <descriptions joined with "; ">`.
- `orphan`: `orphan row accepted although <foreign key> is native`, or
  `the integrity test of <foreign key> did not report the orphan`.
- `integrity_tests`: `<test name>: <status> <message>` per test that did
  not pass.
- any check that raises: `str()` of the exception.
