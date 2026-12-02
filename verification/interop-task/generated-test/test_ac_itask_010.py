# hotdocs-criterion: sha256:5830cb8ddecfbccad363001a3cff9f6bdad8e238bf716e57e008838a3d63150e
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import interop_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen")


def _module_path(slug):
    base = _gen_dir() / slug
    name = slug.replace("-", "_")
    flat = base / (name + ".py")
    if flat.is_file():
        return flat
    return base / name / "__init__.py"


def _get_or_load(slug):
    name = slug.replace("-", "_")
    path = _module_path(slug).resolve()
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), name)


@pytest.fixture
def restore_modules():
    names = ["connectors", "catalog_introspector"]
    saved = {n: sys.modules.get(n) for n in names}
    present = {n: (n in sys.modules) for n in names}
    yield
    for n in names:
        if present[n]:
            sys.modules[n] = saved[n]
        else:
            sys.modules.pop(n, None)


def test_query_error_from_introspection_returns_1(tmp_path, capsys, monkeypatch, restore_modules):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project_dir / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)

    connectors = _get_or_load("connectors")
    catalog_introspector = _get_or_load("catalog-introspector")
    QueryError = connectors.QueryError

    def fake_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        raise QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", fake_introspect)

    d = str(project_dir)
    rc = interop_task.main(
        [
            "import",
            "warehouse",
            "--schema",
            "main",
            "--out",
            "models/imported",
            "--project-dir",
            d,
            "--profiles-dir",
            d,
        ]
    )

    captured = capsys.readouterr()
    assert rc == 1
    assert "error: " in captured.err
    assert "boom" in captured.err
    assert not os.path.exists(os.path.join(d, "models", "imported"))