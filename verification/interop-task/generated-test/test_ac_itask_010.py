# hotdocs-criterion: sha256:f5f94a106032c198ab68d181175f57fac6ebc3625773de7b671651d0fce2a52d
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


def _dependency_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _get_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def test_ac_itask_010_introspection_query_error_returns_1(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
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
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")

    connectors = _get_dependency("connectors")
    catalog_introspector = _get_dependency("catalog-introspector")

    def fake_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        raise connectors.QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", fake_introspect)
    monkeypatch.chdir(tmp_path)

    d = str(project_dir)
    try:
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
    except BaseException as exc:  # pragma: no cover - failure path
        raise AssertionError("main raised " + repr(exc))

    captured = capsys.readouterr()
    assert rc == 1, "stderr: " + captured.err
    assert "error: " in captured.err
    assert "boom" in captured.err
    assert not os.path.exists(os.path.join(d, "models", "imported"))