# R-EXEC-001

**R-EXEC-001** — When `plan.has_destructive` is true and `allow_destructive` is false, `apply` MUST raise `PolicyRefused` before executing any SQL, whose message starts with the line `plan has destructive changes and allow_destructive is false:` and then lists every destructive step once per run of consecutive destructive steps sharing `description` and `unique_id`: `[<index>] <description>` for a run of one step, `[<first index>-<last index>] <description>` for a longer run, so a change rendered as many statements is listed once.
