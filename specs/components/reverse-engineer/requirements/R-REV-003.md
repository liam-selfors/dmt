# R-REV-003

**R-REV-003** — With `keep_constraint_names` true, primary key, unique key, foreign key and check names MUST be written (`primary_key` in its long form `{columns, name}`); with false they MUST be omitted so dmt's defaults apply. Index names follow `keep_index_names` the same way, on their own: every database keeps an index's name, even one whose constraint names dmt can't rely on (such as DuckDB), so an index written without its name would be renamed to dmt's default by the next plan (liam-selfors/dmt#73).
