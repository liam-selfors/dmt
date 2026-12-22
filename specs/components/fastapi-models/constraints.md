# FastAPI Models — Non-Functional Constraints

- **Pure and deterministic.** No file, network or clock access; the same
  arguments give the same text.
- **Valid Python 3.11.** The text compiles for every API that
  `api-compiler` accepts, whatever its names: names from the model are
  written only as `python_name`s or as `repr` string literals.
- **The generated text imports nothing of dmt.**
- **Imports of the text:** `models.py` the standard library and pydantic
  2; `tables.py` SQLAlchemy 2.0 or later.
- **Tests** write the text to a temporary directory and import it.
