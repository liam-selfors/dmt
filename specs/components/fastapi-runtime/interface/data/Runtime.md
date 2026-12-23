# `runtime.py`

```
class Runtime:
    def __init__(self, database_url, *, tables, references=None, user=None,
                 current_user=None, settings=None, clock=None, time_zone="UTC",
                 lock_timeout=5.0, engine_options=None)
    engine; signed_in; anyone
    def run(self, route, *, user=None, path=None, body=None, query=None) -> Response
class Route      # frozen dataclass, below
class Lookup     # frozen dataclass: entity, columns, missing
class Refusal(Exception)              # code
class ConfigurationError(Exception)
def load_function(import_path, route_name) -> Callable
def install(app, *, max_body_bytes) -> None
```

- `database_url` — a SQLAlchemy URL of a PostgreSQL or DuckDB database.
- `tables` — SQLAlchemy `Table`s by entity name. `references` — refusal
  code by `(schema, table, foreign key constraint name)`, as stored.
- `user` — `(<entity name>, <key column>)`, or `None`.
- `current_user` — a FastAPI dependency returning the key of the
  signed-in user, or `None`.
- `clock` — a function returning an aware `datetime`; default, the
  current time. `engine_options` — a mapping of keyword arguments for
  `create_engine`.
- `signed_in`, `anyone` — FastAPI dependencies that return the user's
  key; `signed_in` refuses a request without one.

`Route(name, work, access="signed_in", write=False, lookups=(),
guard=None, lock=None, returns=None, status=200, refusals={})`: `work` is
called with a Context; `lock` is an entity name; `returns` is an object
with pydantic `TypeAdapter`'s `validate_python` and `dump_json`; `refusals`
maps a code to a status. `Lookup.columns` is a tuple of `(<column key>,
<path param>)`.

## Context

| Attribute | Value |
| --- | --- |
| `connection` | The SQLAlchemy `Connection` of the open transaction. |
| `tables` | Read-only mapping of the tables. |
| `path` | The looked-up rows by entity name. |
| `user` | The user's row, or `None`. |
| `body`, `query` | The dicts `run` was given, else `None` and `{}`. |
| `now()`, `today()` | The clock, read at the call, in `time_zone`: an aware `datetime`, a `date`. |
| `settings` | The object given to the `Runtime`. |
| `refuse(code)` | Returns a `Refusal`, to raise. |

A row is a read-only mapping of every column's `key` to its value.
