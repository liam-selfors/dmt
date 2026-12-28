# Diff Engine — Testing

Dialects. "BaseDialect" is `dialect-core`'s `BaseDialect()`. A "fake
dialect" (also "the duckdb-like fake dialect", "a snowflake-named fake
dialect" "a BaseDialect subclass named X", or a dialect a criterion describes
only by what it changes, such as "a dialect whose capabilities set
drop_constraint false") is a subclass of
`BaseDialect` whose `name` is the platform it is named after (`duckdb`
when none is named) and whose `variant` is `None`; every method and
hook is BaseDialect's unless the criterion overrides it. `BaseDialect.capabilities` is one `Capabilities`
object that every instance shares, so a dialect whose capabilities
differ sets its own copy, `dataclasses.replace(BaseDialect.capabilities,
dialect=<its name>, <field>=<value>, ...)`, in its class or `__init__`, so
`capabilities.dialect` and `name` agree; a test never changes
the shared object.

Nodes. The manifest, the catalog and `previous` are `manifest-types`
`Manifest` values the test builds. Unless the criterion says otherwise:

- the package is `shop`, an entity's unique id is `entity.shop.<name>`,
  and a foreign key's `ref_unique_id` is the referenced entity's;
- a catalog table node has `resource_type` `table` and unique id
  `table.<relation key>`, as `build_catalog` makes it, and a catalog
  foreign key's `ref_unique_id` is `table.<referenced relation key>`;
- column types are the logical types the criterion names (`integer`,
  `string(20)`), and `integer` on both sides where it names none; a catalog column has `meta.physical_type` only where
  the criterion gives one;
- a column's `nullable`, `default`, `identity` and `description` are
  the same on both sides, and a table has no key, check, index or grant
  the criterion doesn't name;
- "the catalog holds the same" columns or constraints means the same
  names and values, spelled the same;
- `previous` is `None`; "previous equals the manifest" means the same
  `Manifest`.

`modes` has an entry for every entity of the manifest, mapping each of
its constraint names to a mode, `native` unless the criterion gives
another.

Results. `changes` are in the order of R-DIFF-012: by relation key,
then by kind in the order of the table in `interface/data/ChangeSet.md`,
then by column or constraint name. A criterion may name changes in
another order; the test still expects R-DIFF-012's. A criterion that gives "the changes" or
"exactly" lists every change; "the
only change for X" means no other change has relation key X. A change
"for" a column or constraint is the one whose `column` or `constraint`
(see `interface/data/ChangeSet.md`) is that name.
