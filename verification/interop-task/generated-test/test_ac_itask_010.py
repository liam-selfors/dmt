# hotdocs-criterion: sha256:30de16ff25e2ecc8ccc9a0a363353a0c227d52ab7d161af662c0ba7a4986d44c
import importlib.util
import os
import sys
from pathlib import Path

import interop_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _shared_module(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def test_ac_itask_010_query_error_from_introspection_returns_1(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "shop"
    _write_project(project_dir)

    connectors = _shared_module("connectors")
    catalog_introspector = _shared_module("catalog-introspector")

    query_error_cls = connectors.QueryError

    def failing_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        raise query_error_cls("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", failing_introspect)

    d = str(project_dir)
    result = interop_task.main(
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
    assert result == 1
    assert "error: " in captured.err
    assert "boom" in captured.err
    assert not os.path.exists(os.path.join(d, "models", "imported"))