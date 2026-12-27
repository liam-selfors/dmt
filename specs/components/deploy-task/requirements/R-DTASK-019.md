# R-DTASK-019

**R-DTASK-019** — When the step that fails during `dmt apply` has `kind` `create_extension` and its error message contains `permission denied` (in any case) but not `permission denied for database`, the error MUST be followed by the line `could not create extension <name>: the role needs the right to create it, or an administrator can run CREATE EXTENSION <name> first, after which dmt leaves it alone`; any other error is printed with no such line (D18, D19).
