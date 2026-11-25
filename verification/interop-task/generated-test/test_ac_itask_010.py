# hotdocs-criterion: sha256:5bc99ce2e2d4d49d44f0dab281a07690b894081837a2eaacae9aa6b1cff938e3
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
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _get_or_load(slug, monkeypatch):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    if existing is not None:
        monkeypatch.setitem(sys.modules, module_name, existing)
    else:
        monkeypatch.delitem(sys.modules, module_name, raising=False)
    return load_module(str(path), module_name)


def _write_project(project_dir):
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


def test_ac_itask_010_query_error_from_introspect_returns_1(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_project(project_dir)

    connectors = _get_or_load("connectors", monkeypatch)
    catalog_introspector = _get_or_load("catalog-introspector", monkeypatch)

    def fake_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        raise connectors.QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", fake_introspect)

    d = str(project_dir)
    argv = [
        "import", "warehouse",
        "--schema", "main",
        "--out", "models/imported",
        "--project-dir", d,
        "--profiles-dir", d,
    ]

    try:
        rc = interop_task.main(argv)
    except BaseException as exc:  # pragma: no cover - failure path
        raise AssertionError("main raised: " + repr(exc))

    captured = capsys.readouterr()
    assert rc == 1, (rc, captured.err)
    assert "error: " in captured.err
    assert "boom" in captured.err
    assert not os.path.exists(os.path.join(d, "models", "imported"))
    assert not (Path.cwd() / "models" / "imported").exists() or Path.cwd() == project_dir