# hotdocs-criterion: sha256:d07dc7db3a20d554b1419449043673e96abb43dc28d8c77dbf3429011286d86f
import importlib.util
import json
import os
import sys
from pathlib import Path

import deploy_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(deploy_task.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _shared_module(monkeypatch, slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    # Register under monkeypatch so the entry is restored after the test,
    # and set it before executing the module (dataclasses need it).
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, module_name, module)
    spec.loader.exec_module(module)
    return module


def _write_duckdb_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "customer.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string(100)\n"
    )


def test_ac_dtask_016_query_error_from_introspection_returns_1(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_duckdb_project(project_dir)

    connectors = _shared_module(monkeypatch, "connectors")
    catalog_introspector = _shared_module(monkeypatch, "catalog-introspector")

    QueryError = connectors.QueryError

    def failing_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        raise QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", failing_introspect)

    d = str(project_dir)
    result = deploy_task.main(["plan", "--project-dir", d, "--profiles-dir", d])

    captured = capsys.readouterr()
    assert result == 1, "expected exit 1, got " + repr(result) + "; stderr=" + repr(captured.err)
    assert "error: " in captured.err, repr(captured.err)
    assert "boom" in captured.err, repr(captured.err)
    for line in captured.out.splitlines():
        assert not line.startswith("Plan: "), repr(captured.out)