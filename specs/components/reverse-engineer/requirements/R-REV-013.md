# R-REV-013

**R-REV-013** — `to_model_files` MUST leave out every table, column, key, foreign key, check and index that its catalog node lists in `meta.unmodelled` (dialect-core `Unmodelled.md`), before it looks for name clashes (R-REV-005), and, when `adapter_type` is given, every check not written as `accepted_values` for which `model-compiler`'s `check_problem(<expression>, <names of the columns written>, adapter_type)` isn't `None`. A table with nothing listed is written as before.

`skipped_objects(catalog, adapter_type=...)` MUST return, without writing anything, one line for each thing left out, `skipped <object>: <reason>`:

- for a table with a `table` entry, only `skipped table <schema>.<table>: <reason>`;
- else, for each entry in list order, `<object>` being `<kind> <name> on <schema>.<table>`, with the kinds `primary_key`, `unique` and `foreign_key` written `primary key`, `unique key` and `foreign key`, and `default of <name> on <schema>.<table>` for a `default`; then for each check that `check_problem` refuses, with that reason, and for each default not in the list that `default_problem` refuses in both forms (R-REV-012), with `default_problem`'s reason;
- last, for each of the catalog platform's `views`, `<kind> <schema>.<name>`, the reason being `dmt doesn't model views`, or `dmt doesn't model foreign tables` for a `foreign table`.

Tables come in the order of their unique ids. dmt's own audit tables and the tables of R-REV-009 have no lines here. With nothing left out it returns `[]` (D21, liam-selfors/dmt#80).
