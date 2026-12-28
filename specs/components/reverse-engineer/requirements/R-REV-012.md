# R-REV-012

**R-REV-012** — A column's default MUST be written from the catalog column's `default` and `default_printed` (D16, D21), `default_printed` standing for `default` when it is `None`:

1. No default when `default` is `None` or `identity` is true.
2. The text of `default` as a string, when `model-compiler`'s `default_problem(default)` is `None` and `default_printed` has no cast that matters. Counting `::` outside string literals and double quotes, a cast matters when `default` is `current_timestamp` or `current_date` and there is any, when there are two or more, or when the type of the only one has a length in parentheses. So `'new'::shop.order_status` is `'new'`, and `now()` is `current_timestamp`.
3. Otherwise `{sql: <text>}`, `<text>` being `default_printed` with each run of line breaks, and the spaces and tabs next to it, outside string literals and double quotes replaced by one space, and with no space at either end. So `(now())::date`, `('now'::text)::date` and `'abc'::character varying(2)` stay as they are.
4. When `default_problem(<text>, raw=True)` isn't `None` either, or the catalog node's `meta.unmodelled` lists the column's `default`, no default, and R-REV-013 names it.

`identity: true` MUST be written only for a column of type `smallint`, `integer` or `bigint`.
