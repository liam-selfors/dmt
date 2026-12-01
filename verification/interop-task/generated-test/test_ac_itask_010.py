# hotdocs-criterion: sha256:f143a015b46ac27827242bbc95ca054eed7a91fb947d4d3fca20df6be574b424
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


def _module_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _get_or_load(slug):
    module_name = slug.replace("-", "_")
    path = _module_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_project(tmp_path):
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
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles)
    return project_dir


def test_ac_itask_010_introspection_query_error_returns_1(tmp_path, monkeypatch, capsys):
    project_dir = _write_project(tmp_path)

    connectors = _get_or_load("connectors")
    catalog_introspector = _get_or_load("catalog-introspector")

    def failing_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        raise connectors.QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", failing_introspect)

    d = str(project_dir)
    try:
        rc = interop_task.main([
            "import", "warehouse",
            "--schema", "main",
            "--out", "models/imported",
            "--project-dir", d,
            "--profiles-dir", d,
        ])
    except BaseException as exc:  # noqa: BLE001
        raise AssertionError("main raised instead of returning: " + repr(exc))

    captured = capsys.readouterr()
    assert rc == 1, "expected exit code 1, got " + repr(rc) + "; stderr: " + captured.err
    assert "error: " in captured.err
    assert "boom" in captured.err
    assert not os.path.exists(os.path.join(d, "models", "imported"))