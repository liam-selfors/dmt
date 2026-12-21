# `app.py`, `routes.py`, `resources.py`

`app.py`:

```
create_app(database_url, *, current_user=None, settings=None, clock=None,
           time_zone="UTC", lock_timeout=5.0, engine_options=None,
           docs=False) -> fastapi.FastAPI
```

The arguments are those of `fastapi-runtime`'s `Runtime`
(`Runtime.md`), and `docs` whether the app serves `/docs` and
`/openapi.json`. `app.state.engine` is the SQLAlchemy engine, for the
caller to dispose. Nothing connects before the first request.

`routes.py`: `add_routes(app, runtime)` adds the endpoints to the app.

`resources.py`: for each `list` and `get` endpoint a function of its
name that takes the runtime's Context and returns a list of dicts, or a
dict, keyed by column name.

A `list` route takes one optional query parameter for each filter, and
`limit` (1 to 200, default the page size) and `offset` (0 or more,
default 0). Its answer is a JSON list.
