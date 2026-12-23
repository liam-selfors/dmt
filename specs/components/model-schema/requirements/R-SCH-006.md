# R-SCH-006

**R-SCH-006** — `validate` MUST report, with message `exactly one of type or column is required`, every Field mapping of the `api` section that has both or neither of `type` and `column`. A value that may be a string, a list or a mapping and is none of them gives exactly one issue, `must be a string, a list or a mapping`; one that may be a string or a list, `must be a string or a list`. A violation inside a value of an allowed form is reported at the offending value itself, never as a failure of the alternatives.
