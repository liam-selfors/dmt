# Fixture files

Any `*.yml` or `*.yaml` file at any depth under a fixture path. Each is a
YAML mapping with exactly these top-level keys:

```yaml
version: 1                      # required, must be 1
fixtures:                       # required, a list
  - name: orphan_order          # required, matches ^[A-Za-z_][A-Za-z0-9_]*$, unique in the project
    description: An order whose customer does not exist   # optional string
    setup: [one_customer]       # optional list of fixture names, inserted first
    insert:                     # required, non-empty mapping
      orders:                   # entity name, or <schema>.<name>
        - {id: 1, customer_id: 99, amount: 5}    # non-empty mapping: column -> scalar or null
    expect: caught              # required: rejected | caught | rejected_or_caught | accepted
    constraint: fk_orders_customer   # optional string: the constraint expected to stop the rows
```

No other key is valid at either level. Each `insert` value is a
non-empty list of non-empty mappings whose keys are column names and
whose values are YAML scalars (string, integer, float, boolean, date,
timestamp) or `null`.

`expect`: `rejected` passes when the database raises on an insert;
`caught` when every insert succeeds and an integrity test catches the
rows; `rejected_or_caught` when either happens; `accepted` when neither
does (use it for good rows, typically as another fixture's `setup`).
