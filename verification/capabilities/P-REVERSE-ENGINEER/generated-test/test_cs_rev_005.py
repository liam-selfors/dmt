# hotdocs-criterion: sha256:5051f9db89833cc1ce64dab880e7ef3590b4e4f723001eaabeb09b1b40a5fd00
"""CS-REV-005: importing a dmt-applied warehouse writes exactly the model's
entities (never dmt's own audit tables), keeps the index name ix_q, and the
re-imported model plans with no changes, on duckdb and on postgres."""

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
    for p in Path(interop_task.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _load_component(slug):
    gen = _gen_dir()
    if gen is None:
        return None
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


_CLI = {}


def _main_for(verb):
    if "cli" not in _CLI:
        _CLI["cli"] = _load_component("dmt-cli")
    cli = _CLI["cli"]
    if cli is not None and hasattr(cli, "main"):
        return cli.main
    mod = _load_component("deploy-task")
    if mod is not None and hasattr(mod, "main"):
        return mod.main
    pytest.fail("no component found that owns the verb " + repr(verb))


def run(main, verb, args, project_dir, capsys):
    capsys.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = main(argv)
    out = capsys.readouterr()
    return code, out.out + out.err


def q(value):
    # JSON strings are valid YAML double-quoted scalars.
    return json.dumps(value)


MODEL = (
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
    "    checks:\n"
    "      - expression: " + q("q >= 0") + "\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "        identity: true\n"
    "      - name: sid\n"
    "        type: bigint\n"
    "      - name: oid\n"
    "        type: bigint\n"
    "      - name: q\n"
    "        type: integer\n"
    "    unique_keys:\n"
    "      - columns: [sid, oid]\n"
    "    indexes:\n"
    "      - name: ix_q\n"
    "        columns: [q]\n"
    "    foreign_keys:\n"
    "      - name: stake_sid_fkey\n"
    "        columns: [sid]\n"
    "        references: " + q("ref('subject')") + "\n"
    "        referenced_columns: [id]\n"
    "        enforcement: native\n"
    "      - name: stake_oid_fkey\n"
    "        columns: [oid]\n"
    "        references: " + q("ref('owner')") + "\n"
    "        referenced_columns: [id]\n"
    "        enforcement: native\n"
)


def write_project(project_dir, output_yaml, with_model):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + output_yaml
    )
    if with_model:
        (project_dir / "models").mkdir(exist_ok=True)
        (project_dir / "models" / "shop.yml").write_text(MODEL)


@pytest.fixture(params=["duckdb", "postgres"])
def target(request, tmp_path):
    first = tmp_path / "first"
    first.mkdir()
    if request.param == "duckdb":
        db_path = str((first / "dev.duckdb").resolve())
        output = (
            "      type: duckdb\n"
            "      path: " + q(db_path) + "\n"
            "      schema: main\n"
        )
        yield {"output": output, "schema": "main", "first": first}
        return
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is unset")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_rev_005_" + uuid.uuid4().hex[:12]
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute('CREATE SCHEMA "' + schema + '"')
    output = (
        "      type: postgres\n"
        "      dsn: " + q(dsn) + "\n"
        "      schema: " + q(schema) + "\n"
    )
    try:
        yield {"output": output, "schema": schema, "first": first}
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def test_cs_rev_005_import_of_applied_schema_round_trips(target, tmp_path, capsys):
    first = target["first"]
    second = tmp_path / "second"
    schema = target["schema"]

    write_project(first, target["output"], with_model=True)
    code, output = run(_main_for("apply"), "apply", [], first, capsys)
    assert code == 0, "dmt apply of the first project failed:\n" + output

    write_project(second, target["output"], with_model=False)
    code, output = run(
        interop_task.main,
        "import",
        ["warehouse", "--schema", schema, "--out", "models"],
        second,
        capsys,
    )
    assert code == 0, "dmt import warehouse failed:\n" + output

    models_dir = second / "models"
    written = sorted(p for p in models_dir.rglob("*") if p.is_file())
    names = sorted(p.name for p in written)
    assert names == ["owner.yml", "stake.yml", "subject.yml"], (
        "import wrote " + repr([str(p.relative_to(models_dir)) for p in written])
    )

    stake = next(p for p in written if p.name == "stake.yml")
    stake_text = stake.read_text()
    assert "ix_q" in stake_text, "stake.yml does not name ix_q:\n" + stake_text

    code, output = run(
        _main_for("plan"), "plan", ["--detailed-exitcode"], second, capsys
    )
    assert code == 0, (
        "dmt plan --detailed-exitcode did not report no changes (exit "
        + repr(code) + "):\n" + output
    )