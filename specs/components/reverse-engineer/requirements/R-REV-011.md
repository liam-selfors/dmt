# R-REV-011

**R-REV-011** — A column MUST be written with `accepted_values`, in the order found, in two cases (D21):

1. The catalog column has `meta.enum_type`: its `accepted_values`, the enum's labels. A check that case 2 would take for this column and whose values are the same labels, in any order, is then not written under `checks` either, since the model's `accepted_values` makes it again.
2. Otherwise, for its first check that is a **value list** on that column and, when `keep_constraint_names` is true, whose name is, ignoring case, `ck_<table>_<column>_values`, or the start of that name when the check's name is 63 characters or longer (PostgreSQL cuts longer names). That check MUST NOT also be written under `checks`. With `keep_constraint_names` false, names say nothing (DuckDB makes them up), so the expression alone decides.

A value list is, after removing parentheses that only group and ignoring the case of keywords and spacing, one of these forms, `<col>` being the column's own name, bare (ignoring case) or in double quotes (exactly), and optionally cast with `::text`, `::numeric` or `::double precision`:

| Form | Example, as PostgreSQL prints it unless noted |
| --- | --- |
| `<col> IN (<v>, ...)` | `status IN ('new', 'vip')` (DuckDB) |
| `<col> = ANY (ARRAY[<v>, ...])`, the array optionally cast `::<type>[]` | `((k)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))` |
| `<col> = <v>`, a list of one | `((one)::text = 'a'::text)` |

Each `<v>` is a string literal (`''` is one quote), a number with an optional sign, or `true` or `false`, followed by any casts to types with no length in parentheses (a type's name may be schema-qualified or in double quotes). A string literal that holds a number and whose first cast is to `smallint`, `integer`, `bigint`, `numeric`, `real` or `double precision` is that number (`'-3'::integer` is -3). Values are written as YAML strings, integers, floats or booleans, a float only when its `repr` has exactly the same decimal value as the text.

Any other expression (`NOT IN`, `<>`, `<> ALL`, a null in the list, another column, a function call, a length cast) is not a value list and stays a check.
