# R-LINT-005

**R-LINT-005** — `lint` MUST accept `fixtures` as `interface/library.md` states and, when `require-fixture` is not `off`, emit one entity-level finding (`column` `None`) for each constraint of an entity that no fixture's `constraint` names (case-insensitively), in the order of `interface/data/LintRules.md`, with the message `constraint <constraint name> of entity <entity name> has no fixture`. A fixture whose `constraint` is `None` covers no constraint.
