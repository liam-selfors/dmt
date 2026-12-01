# hotdocs-criterion: sha256:68d6d4ec1ca4cc627cb031fcfd70377691abbc20168202bbbe42891923931943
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


def _write_project(d):
    d = Path(d)
    (d / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(d / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
        "      threads: 1\n"
    )
    (d / "profiles.yml").write_text(profiles)
    models = d / "models"
    models.mkdir()
    (models / "customer.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(200)\n"
    )


def test_ac_dtask_016_introspection_query_error_returns_1(tmp_path, monkeypatch, capsys):
    pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write_project(project_dir)

    connectors = _shared_module("connectors")
    catalog_introspector = _shared_module("catalog-introspector")

    def fake_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        raise connectors.QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", fake_introspect)

    d = str(project_dir)
    try:
        rc = deploy_task.main(["plan", "--project-dir", d, "--profiles-dir", d])
    except BaseException as exc:  # noqa: BLE001
        pytest.fail("main raised " + repr(exc))

    captured = capsys.readouterr()
    assert rc == 1, "stdout=" + captured.out + "\nstderr=" + captured.err
    assert "error: " in captured.err
    assert "boom" in captured.err
    for line in captured.out.splitlines():
        assert not line.startswith("Plan: "), captured.out
    assert "Plan: " not in captured.out