# AC-FIX-002

Covers: R-FIX-002
Kind: generated-test

`M` is AC-FIX-001's manifest plus an entity node `customer` in schema `crm` (unique id `entity.crm_pkg.customer`, column `id` integer).

```gherkin
Given a project directory whose fixtures/a.yml is "version: 2\nfixtures: []\nextra: 1"
And whose fixtures/b.yml holds version 1 and fixtures: [{name: ok1, insert: {core.customer: [{id: 1}]}, expect: accepted}, {name: "bad name", insert: {core.customer: [{id: 1}]}, expect: accepted}, {name: ok1, insert: {core.customer: [{id: 2}]}, expect: accepted}, {name: f4, insert: {customer: [{id: 1}]}, expect: maybe}, {name: f5, insert: {nowhere: [{id: 1}], core.orders: [{id: 1, colour: red, amount: [1]}]}, expect: caught}, {name: f6, setup: [f7, ghost], insert: {core.orders: [{id: 1}]}, expect: caught}, {name: f7, setup: [f6], insert: {core.orders: [{id: 2}]}, expect: caught}, {name: f8, expect: caught}]
And whose fixtures/c.yml is "fixtures: [1"
When load_fixtures(dir, ["fixtures"], M) is called
Then it raises FixtureError whose messages include exactly these, among others: "fixtures/a.yml: version must be 1", "fixtures/a.yml: unknown key extra", "fixtures/b.yml: #2: invalid name bad name", "fixtures/b.yml: ok1: duplicate fixture name ok1", "fixtures/b.yml: f4: expect must be one of rejected, caught, rejected_or_caught, accepted", "fixtures/b.yml: f6: unknown setup fixture ghost", "fixtures/b.yml: f8: missing required key insert"
And one message starts with "fixtures/b.yml: f6: setup cycle f6 -> f7 -> f6" or "fixtures/b.yml: f7: setup cycle f7 -> f6 -> f7"
And one message starts with "fixtures/c.yml: does not parse: "
And str() of the error is its messages joined with newlines
```
