# R-DTASK-019

**R-DTASK-019** — When the step that fails during `dmt apply` has `kind` `create_extension`, the error MUST be followed by the line `could not create extension <name>: the role needs the right to create it, or an administrator can run CREATE EXTENSION <name> first, after which dmt leaves it alone` (D18).
