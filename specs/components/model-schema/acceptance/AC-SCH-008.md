# AC-SCH-008

Covers: R-SCH-005
Kind: generated-test

```gherkin
Given a valid document with an api that has one resource (entity ref('product'), path "/products", operations list, get, create with columns ["slug"] and update with columns ["slug"]), one route with a query field and one shape S {"f": "integer"}
When validate is called on a copy with, one at a time, an empty value for: the resource's key (as a list), its columns, create's columns, update's columns, the shape S, and the accepted_values of S's field written as a mapping
Then each gives exactly one issue, "must not be empty", at that value's pointer
And a list operation's filters [] and sort [], an empty query mapping, and empty resources, routes and shapes give no issue
And create without columns and update without columns each give "missing required key columns" at the operation; not_found {"a": "b", "c": "D"} gives one issue at "/api/not_found/c"; and current_user without entity gives "missing required key entity"
```
