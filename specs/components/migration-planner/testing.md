# Migration Planner — Testing

Dialects. "BaseDialect" or "the dialect-core BaseDialect" is
`dialect-core`'s `BaseDialect()` (its name is `ansi`). "The duckdb-named
BaseDialect" and "a BaseDialect subclass named X" are subclasses of
`BaseDialect` with that `name` and `variant` `None`, every method
BaseDialect's unless the criterion overrides it. `BaseDialect.capabilities`
is one `Capabilities` object that every instance shares, so a dialect
whose capabilities differ sets its own copy with
`dataclasses.replace(BaseDialect.capabilities, dialect=<its name>,
<field>=<value>, ...)`, so `capabilities.dialect` and `name` agree; a
test never changes the shared object. These are used by name:

- `Pg`: a BaseDialect subclass named `postgres`, capabilities `indexes`
  true, `fold_identifier(name)` returning `name.lower()`,
  `create_extension(name, schema)` returning `["CREATE EXTENSION IF NOT
  EXISTS " + name + (" SCHEMA " + schema if schema else "")]`, and
  `create_index` writing each column followed by its opclass from the
  index's `postgres`, such as `(label gin_trgm_ops)`, when there is one;
  quoting off.
- `Lake`: a BaseDialect subclass named `lake`, capabilities
  `constraint_names` false, whose `drop_constraint` raises
  `UnsupportedOperation("drop_constraint is not supported on lake")`.
- "on duckdb", with no database, means adapter type `duckdb` and the
  duckdb-named BaseDialect. A criterion that executes the plan's SQL on
  a DuckDB database uses the dialect `dialect-duckdb` provides.

Nodes. Manifests, catalogs and `previous` are `manifest-types`
`Manifest` values the test builds, or a catalog `build_catalog` makes
from a database where the criterion says so. Unless the criterion says
otherwise: project and package `shop`, target `dev`; an entity's unique
id is `entity.shop.<name>`; a catalog table's is `table.<relation key>`;
columns are nullable with no default, and a table has no key, check,
index or grant the criterion doesn't name; every constraint's mode is
`native`; `previous` is `None`. `manifest.defaults["constraint_validation"]`
is `"immediate"` when absent, or `"deferred"` (R-PLAN-013).

Steps. Each SQL statement is a step of its own. Where the dialect
renders one change as several statements (a rebuild, an extension whose
schema is created first), they are consecutive steps with the same
`kind`, `classification`, `unique_id` and `description`, and
`group_steps` gives them as one group. "A rebuild_table step for X" or
"every step is a rebuild_table step" speaks of each of them; "one
rebuild" or "one change" means one `group_steps` group.
