# jaffle_enterprise

An example dmt project: 15 entities in four schemas (`core`, `sales`,
`inventory`, `hr`) plus three conformed dimensions from the local package
`../shared_dims` (deployed to `dims`). It covers:

- an FK cycle (`department.head_employee_id` <-> `employee.department_id`)
  and self-references (`employee.manager_id`, `product_category.parent_category_id`);
- composite primary keys (`product_supplier`, `sales_order_line`, `stock_level`);
- a one-to-one relationship (`order_return` -> `shipment`);
- domains (`money` with a check, `email_address` with PII classification),
  an `audit` column template, accepted values, defaults and identity columns;
- cross-package references (`ref('shared_dims', 'dim_date')`);
- a constraint fixture (`fixtures/sales.yml`) proving an orphan payment
  is rejected or caught on every target.

```
dmt deps                       # installs ../shared_dims and writes package-lock.yml
dmt compile && dmt lint
dmt plan && dmt apply && dmt test --all
dmt test --fixtures            # insert known-bad rows, check they are stopped, roll back
dmt docs generate && dmt docs serve
dmt apply --target pg          # PostgreSQL; set PGUSER/PGHOST/DMT_PASSWORD as needed
```
