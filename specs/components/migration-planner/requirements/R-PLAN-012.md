# R-PLAN-012

**R-PLAN-012** — For every planned `add_constraint` change of an entity the catalog already holds (not one created or rebuilt by this plan), `plan` MUST call `dialect.add_constraint_warning(<desired node>, <kind>, <constraint>, <resolved mode>)` and, when it returns a message, add that message to the planner's warnings, in step order and once per change.
