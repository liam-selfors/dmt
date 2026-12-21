# hotdocs-criterion: sha256:e138bc65120e48aaad817ffc0d871c071157d25e70a69e326b918b2dcceede20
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


def _same_file(module, path):
    f = getattr(module, "__file__", None)
    if not f:
        return False
    try:
        return os.path.realpath(f) == os.path.realpath(str(path))
    except Exception:
        return False


def _get_or_load(monkeypatch, slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and _same_file(existing, path):
        # Record the current entry so it is restored after the test.
        monkeypatch.setitem(sys.modules, module_name, existing)
        return existing
    # Record the prior state (restored or removed on undo), then load.
    monkeypatch.setitem(sys.modules, module_name, existing)
    return load_module(str(path), module_name)


def test_import_warehouse_query_error_returns_1(tmp_path, monkeypatch, capsys):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)

    monkeypatch.chdir(project)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    connectors = _get_or_load(monkeypatch, "connectors")
    catalog_introspector = _get_or_load(monkeypatch, "catalog-introspector")

    log_path = tmp_path / "introspect_calls.log"

    def fake_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        with open(str(log_path), "a") as fh:
            fh.write("called\n")
        raise connectors.QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", fake_introspect)

    d = str(project)
    rc = interop_task.main([
        "import", "warehouse",
        "--schema", "main",
        "--out", "models/imported",
        "--project-dir", d,
        "--profiles-dir", d,
    ])

    captured = capsys.readouterr()
    assert rc == 1, (rc, captured.err)
    assert "error: " in captured.err
    assert "boom" in captured.err
    assert not (project / "models" / "imported").exists()