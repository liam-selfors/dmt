# FastAPI Routes — Non-Functional Constraints

- **Pure and deterministic.** No file, network or clock access; the same
  arguments give the same text.
- **Valid Python 3.11.** The text compiles for every API that
  `api-compiler` accepts, whatever its names: names from the model are
  written only as `python_name`s or as `repr` string literals.
- **The generated text imports nothing of dmt.**
- **Imports of the text:** the standard library, FastAPI, pydantic,
  SQLAlchemy and, relatively, the package's own modules.
- **Generated routes hold no logic.** Order, transactions and errors are
  the runtime's; a route function only names its values.
- **Import paths.** An endpoint's `handler` and `guard` are
  `"<module>:<name>"`, as in `specs/product/api-from-model.md`
  (`"shop_rules:order_product"`), and are passed to `load_function` as
  they are. Tests write such a module to a directory on `sys.path` and
  name its functions with a colon, never as `<module>.<name>`.
- **Tests** write these files with those of `fastapi-models` and
  `fastapi-runtime` to a package in a temporary directory, and use
  FastAPI's `TestClient` on a DuckDB file.
