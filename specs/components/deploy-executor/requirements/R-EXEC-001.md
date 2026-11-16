# R-EXEC-001

**R-EXEC-001** — When `plan.has_destructive` is true and `allow_destructive` is false, `apply` MUST raise `PolicyRefused` whose message lists every destructive step as `[<index>] <description>`, before executing any SQL.
