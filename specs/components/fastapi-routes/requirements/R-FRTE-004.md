# R-FRTE-004

**R-FRTE-004** — A `list` function MUST select the endpoint's `columns` of the rows whose `parent` columns equal those of the last looked-up row and whose filter columns equal the values sent, all combined with AND, in the order of `sort`, nulls last in both directions, limited by `limit` and `offset`, in one statement. A `get` function MUST return the `columns` of the looked-up row without another query. Values from the request MUST be bound parameters.
