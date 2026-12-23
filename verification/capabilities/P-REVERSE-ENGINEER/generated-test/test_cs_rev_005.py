# hotdocs-criterion: sha256:e075f79120e9ab3ba16327589b0bacebba821e3f91198d58f60533a363042660
"""CS-REV-005: importing a warehouse that dmt itself deployed skips dmt's
own tables (dmt_audit, dmt_deploy_lock), keeps the index name ix_q, and
the imported model plans back to no changes (liam-selfors/dmt#73)."""

import importlib.util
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


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )


def _load_component(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _dmt_cli():
    return _load_component("dmt-cli")


def _run(main, verb_args, project_dir, capsys):
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: subject\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "  - name: owner\n"
    "    columns:\n"
    "      - {name: id, type: bigint, primary_key: true}\n"
    "  - name: stake\n"
    "    columns:\n"
    "      - {name: id, type: bigint, identity: true, primary_key: true}\n"
    "      - {name: sid, type: bigint}\n"
    "      - {name: oid, type: bigint}\n"
    "      - {name: q, type: integer}\n"
    "    unique_keys:\n"
    "      - {columns: [sid, oid]}\n"
    "    checks:\n"
    "      - {expression: \"q >= 0\"}\n"
    "    indexes:\n"
    "      - {name: ix_q, columns: [q]}\n"
    "    foreign_keys:\n"
    "      - {name: fk_stake_sid, columns: [sid], references: \"ref('subject')\", "
    "referenced_columns: [id], enforcement: native}\n"
    "      - {name: fk_stake_oid, columns: [oid], references: \"ref('owner')\", "
    "referenced_columns: [id], enforcement: native}\n"
)


def _profiles_text(kind, first_dir, schema, dsn):
    if kind == "duckdb":
        db_path = str(Path(first_dir).resolve() / "dev.duckdb")
        output = (
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
    else:
        output = (
            "      type: postgres\n"
            "      dsn: " + repr(dsn) + "\n"
            "      schema: " + repr(schema) + "\n"
        )
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        + output
    )


def _write_project(project_dir, profiles_text, with_model):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(profiles_text)
    if with_model:
        models = project_dir / "models"
        models.mkdir(parents=True, exist_ok=True)
        (models / "model.yml").write_text(MODEL_YAML)


def _drop_pg_schema(dsn, schema):
    psycopg = pytest.importorskip("psycopg")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


@pytest.mark.parametrize("kind", ["duckdb", "postgres"])
def test_cs_rev_005_import_skips_dmt_tables_and_keeps_index_names(kind, tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if kind == "postgres":
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is unset")
        pytest.importorskip("psycopg")
        schema = "dmt_rev005_" + uuid.uuid4().hex[:12]
    else:
        schema = "main"

    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    profiles = _profiles_text(kind, first, schema, dsn)

    cli = _dmt_cli()

    try:
        _write_project(first, profiles, with_model=True)
        code, out = _run(cli.main, ["apply"], first, capsys)
        assert code == 0, "dmt apply failed (" + str(code) + "):\n" + out

        _write_project(second, profiles, with_model=False)

        code, out = _run(
            interop_task.main,
            ["import", "warehouse", "--schema", schema, "--out", "models"],
            second,
            capsys,
        )
        assert code == 0, "dmt import warehouse failed (" + str(code) + "):\n" + out

        models_dir = second / "models"
        written = sorted(p for p in models_dir.rglob("*") if p.is_file())
        names = sorted(p.name for p in written)
        assert names == sorted(["subject.yml", "owner.yml", "stake.yml"]), (
            "import wrote " + repr([str(p.relative_to(second)) for p in written])
        )

        stake_text = next(p for p in written if p.name == "stake.yml").read_text()
        assert "ix_q" in stake_text, "stake.yml does not name ix_q:\n" + stake_text
        for p in written:
            text = p.read_text()
            assert "dmt_audit" not in text
            assert "dmt_deploy_lock" not in text

        code, out = _run(
            cli.main, ["plan", "--detailed-exitcode"], second, capsys
        )
        assert code == 0, (
            "dmt plan --detailed-exitcode exited " + str(code) + ":\n" + out
        )
    finally:
        if kind == "postgres":
            _drop_pg_schema(dsn, schema)