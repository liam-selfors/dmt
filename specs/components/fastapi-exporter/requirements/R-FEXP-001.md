# R-FEXP-001

**R-FEXP-001** — `export` MUST return, in this order, `__init__.py`, `app.py`, `models.py`, `resources.py`, `routes.py`, `runtime.py` and `tables.py`, made from `api_from_dict(manifest.api)`; every text MUST start with `FIRST_LINE` and a newline, end with one newline, and compile. `__init__.py` MUST import `create_app` from `.app`. The files, in a directory of any name that is a Python identifier, MUST form a package that imports with only the `fastapi` extra's packages.
