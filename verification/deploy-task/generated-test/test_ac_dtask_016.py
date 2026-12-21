# hotdocs-criterion: sha256:babe02081b700fd973cede13e2d25af7f5720b19eb659b3e9c6ca40e8c62b71c
import importlib.util
import os
import sys
from pathlib import Path

import pytest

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


def _shared_module(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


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
        + "      path: " + repr(db_path) + "\n"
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
    pytest.importorskip("duckdb")

    connectors = _shared_module("connectors")
    catalog_introspector = _shared_module("catalog-introspector")
    assert sys.modules.get("catalog_introspector") is catalog_introspector

    def raising_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        raise connectors.QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", raising_introspect)

    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_duckdb_project(project_dir)
    d = str(project_dir)

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    rc = deploy_task.main(["plan", "--project-dir", d, "--profiles-dir", d])

    captured = capsys.readouterr()
    assert rc == 1, "stdout=" + repr(captured.out) + " stderr=" + repr(captured.err)
    assert "error: " in captured.err
    assert "boom" in captured.err
    for line in captured.out.splitlines():
        assert not line.startswith("Plan: "), repr(captured.out)
    assert "Plan: " not in captured.out