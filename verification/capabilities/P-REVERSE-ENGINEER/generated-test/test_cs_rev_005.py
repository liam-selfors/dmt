# hotdocs-criterion: sha256:40d5c72572788274901710ac08dcaa02c2da8c872931289c3f1c976d3bcc6b93
"""CS-REV-005: importing a warehouse that dmt itself applied (including the
audit tables) writes exactly the three entity files, keeps the index name,
and plans back to no changes, on duckdb and on postgres."""

import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path

import pytest

import catalog_introspector
import connectors
import ddl_importer
import diff_engine
import interop_task
import reverse_engineer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )


_CLI = None


def _dmt_cli():
    global _CLI
    if _CLI is not None:
        return _CLI
    base = _gen_dir() / "dmt-cli"
    flat = base / "dmt_cli.py"
    path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
    existing = sys.modules.get("dmt_cli")
    if existing is not None and getattr(existing, "__file__", None) and Path(
        existing.__file__
    ).resolve() == path.resolve():
        _CLI = existing
    else:
        _CLI = load_module(str(path), "dmt_cli")
    return _CLI


def run_dmt(project, args):
    argv = list(args) + [
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    return _dmt_cli().main(argv)


def write_project(project, output_yaml):
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + output_yaml
    )


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: subject\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: owner\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: stake\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        identity: true\n"
    "        primary_key: true\n"
    "      - name: sid\n"
    "        type: bigint\n"
    "      - name: oid\n"
    "        type: bigint\n"
    "      - name: q\n"
    "        type: integer\n"
    "    unique_keys:\n"
    "      - columns: [sid, oid]\n"
    "    checks:\n"
    "      - expression: \"q >= 0\"\n"
    "    indexes:\n"
    "      - name: ix_q\n"
    "        columns: [q]\n"
    "    foreign_keys:\n"
    "      - columns: [sid]\n"
    "        references: \"ref('subject')\"\n"
    "        referenced_columns: [id]\n"
    "        enforcement: native\n"
    "      - columns: [oid]\n"
    "        references: \"ref('owner')\"\n"
    "        referenced_columns: [id]\n"
    "        enforcement: native\n"
)


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    if request.param == "duckdb":
        db_path = str((tmp_path / "first" / "dev.duckdb").resolve())
        output = (
            "      type: duckdb\n"
            + "      path: " + json.dumps(db_path) + "\n"
            + "      schema: main\n"
        )
        yield {"output": output, "schema": "main"}
        return

    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_rev_005_" + uuid.uuid4().hex[:12]
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute('CREATE SCHEMA "' + schema + '"')
    output = (
        "      type: postgres\n"
        + "      dsn: " + json.dumps(dsn) + "\n"
        + "      schema: " + json.dumps(schema) + "\n"
    )
    try:
        yield {"output": output, "schema": schema}
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def test_cs_rev_005_import_of_applied_schema_round_trips(target, tmp_path, capsys):
    first = tmp_path / "first"
    write_project(first, target["output"])
    (first / "models").mkdir()
    (first / "models" / "shop.yml").write_text(MODEL_YAML)

    rc = run_dmt(first, ["apply"])
    out = capsys.readouterr()
    assert rc == 0, "dmt apply failed: " + out.out + out.err

    second = tmp_path / "second"
    write_project(second, target["output"])

    rc = run_dmt(
        second,
        ["import", "warehouse", "--schema", target["schema"], "--out", "models"],
    )
    out = capsys.readouterr()
    assert rc == 0, "dmt import warehouse failed: " + out.out + out.err

    models = second / "models"
    written = sorted(p for p in models.rglob("*") if p.is_file())
    names = sorted(p.name for p in written)
    assert names == sorted(["subject.yml", "owner.yml", "stake.yml"]), (
        "import wrote " + repr([str(p.relative_to(models)) for p in written])
    )

    stake = next(p for p in written if p.name == "stake.yml")
    assert "ix_q" in stake.read_text(), "stake.yml does not name its index ix_q"

    rc = run_dmt(second, ["plan", "--detailed-exitcode"])
    out = capsys.readouterr()
    assert rc == 0, "plan is not empty (exit " + repr(rc) + "): " + out.out + out.err