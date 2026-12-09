# AC-EXEC-008

Covers: R-EXEC-008
Kind: generated-test

```gherkin
Given dmt-logging configured json at level debug to a buffer and a successful two-step apply whose steps are two different changes
When apply runs
Then the buffer has, for index 1 and then index 2, a debug apply.step.start event followed by an info apply.step.done event, both carrying the step's kind, the done event with the step's description as message (the start event's message is not checked), and the done events have label "[1]" and "[2]"
And when dmt-logging is configured at level info instead, a second apply on a fresh target leaves exactly two apply events in the buffer, both apply.step.done

Given dmt-logging configured json at level debug to a buffer and a successful apply of a plan whose step 1 creates schema core (described "create schema core") and whose steps 2 and 3 are create_table steps of one entity both described "create table core.customer" (a CREATE TABLE and a COMMENT ON TABLE)
When apply runs
Then the buffer has three apply.step.start events (indexes 1, 2, 3) and exactly two apply.step.done events: index 1, last 1, label "[1]", message "create schema core"; then index 2, last 3, label "[2-3]", message "create table core.customer", logged after the start event of index 3
```
