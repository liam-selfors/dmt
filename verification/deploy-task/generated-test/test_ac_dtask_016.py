# hotdocs-criterion: sha256:a3e8320142995ec55898f351a64955678dd813a2c7ca6d6505aa42fe42778df2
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


def _get_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_duckdb_project(d):
    _write(
        os.path.join(d, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    db_path = os.path.join(d, "dev.duckdb")
    _write(
        os.path.join(d, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(d, "models", "customer.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string(100)\n",
    )


def test_ac_dtask_016_query_error_from_introspection_returns_1(tmp_path, monkeypatch, capsys):
    project = tmp_path / "project"
    project.mkdir()
    d = str(project)
    _build_duckdb_project(d)

    log_path = str(tmp_path / "introspect_calls.log")

    connectors = _get_dep("connectors")
    catalog_introspector = _get_dep("catalog-introspector")

    def fake_introspect(connection, dialect, schemas, *, database=None, repo_root=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write("introspect\n")
        raise connectors.QueryError("SELECT 1", "boom")

    monkeypatch.setattr(catalog_introspector, "introspect", fake_introspect)

    rc = deploy_task.main(["plan", "--project-dir", d, "--profiles-dir", d])

    captured = capsys.readouterr()
    assert rc == 1, "expected exit code 1, got " + repr(rc) + "; stderr=" + repr(captured.err)
    assert "error: " in captured.err
    assert "boom" in captured.err
    for line in captured.out.splitlines():
        assert not line.startswith("Plan: "), "unexpected Plan line: " + repr(line)
    assert "Plan: " not in captured.out

    assert os.path.isfile(log_path)
    with open(log_path, encoding="utf-8") as fh:
        assert "introspect" in fh.read()