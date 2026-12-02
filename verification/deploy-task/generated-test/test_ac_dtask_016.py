# hotdocs-criterion: sha256:ecd031453b35f8cd3efe16020ec31c4405af8189c89557f1c3d464b7839907d3
import importlib.util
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


def _write_duckdb_project(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
        "profile: shop\n"
    )
    db_path = str(root / "dev.duckdb")
    (root / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    models = root / "models"
    models.mkdir()
    (models / "customer.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: string\n"
    )


def test_plan_query_error_from_introspection_returns_1(tmp_path, monkeypatch, capsys):
    project = tmp_path / "proj"
    _write_duckdb_project(project)
    monkeypatch.chdir(project)

    connectors = _shared_module("connectors")
    catalog_introspector = _shared_module("catalog-introspector")

    log_path = tmp_path / "introspect_calls.log"

    def fake_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        with open(log_path, "a") as fh:
            fh.write("introspect\n")
        raise connectors.QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", fake_introspect)

    d = str(project)
    try:
        rc = deploy_task.main(["plan", "--project-dir", d, "--profiles-dir", d])
    except BaseException as exc:  # pragma: no cover - failure path
        raise AssertionError("main raised " + repr(exc))

    captured = capsys.readouterr()
    assert rc == 1, (rc, captured.out, captured.err)
    assert "error: " in captured.err, captured.err
    assert "boom" in captured.err, captured.err
    assert not any(line.startswith("Plan: ") for line in captured.out.splitlines()), captured.out
    assert "Plan: " not in captured.out, captured.out
    assert log_path.is_file() and os.path.getsize(log_path) > 0