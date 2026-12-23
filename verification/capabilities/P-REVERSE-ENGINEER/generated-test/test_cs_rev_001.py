# hotdocs-criterion: sha256:15d937f17d5a8b9074ab48663b3a6d84379930646984c05ab63f4c5559b59ba8
"""CS-REV-001: importing a duckdb warehouse yields model files that compile,
and a plan against the same database afterwards contains no steps."""

import importlib.util
import json
import sys
from pathlib import Path

import catalog_introspector
import connectors
import ddl_importer
import diff_engine
import interop_task
import reverse_engineer

import duckdb


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_dmt_cli():
    gen = next(
        p
        for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "dmt-cli"
    flat = base / "dmt_cli.py"
    path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
    existing = sys.modules.get("dmt_cli")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_cli")


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project_dir / "models").mkdir()
    return db_path


def _build_database(db_path):
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.customer ("
            "id BIGINT PRIMARY KEY, "
            "name VARCHAR NOT NULL)"
        )
        con.execute(
            "CREATE TABLE main.orders ("
            "id BIGINT PRIMARY KEY, "
            "customer_id BIGINT NOT NULL REFERENCES main.customer (id), "
            "amount DECIMAL(12,2))"
        )
    finally:
        con.close()


def _run(cli, argv, project_dir, capsys):
    full = list(argv) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = cli.main(full)
    out = capsys.readouterr()
    return code, out.out + out.err


def _collect_steps(value):
    """Find every 'steps' list in a plan.json document."""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "steps" and isinstance(item, list):
                found.append(item)
            else:
                found.extend(_collect_steps(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_collect_steps(item))
    return found


def test_cs_rev_001_import_compiles_and_plan_is_empty(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)
    _build_database(db_path)

    cli = _load_dmt_cli()

    # Import the warehouse.
    code, output = _run(
        cli,
        ["import", "warehouse", "--schema", "main", "--out", "models/imported"],
        project_dir,
        capsys,
    )
    assert code == 0, "import failed (" + repr(code) + "): " + output

    out_dir = project_dir / "models" / "imported"
    written = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert written, "import wrote no model files under " + str(out_dir)
    stems = {p.stem.lower() for p in written}
    assert "customer" in stems, "no model file for customer: " + repr(written)
    assert "orders" in stems, "no model file for orders: " + repr(written)
    orders_text = next(p for p in written if p.stem.lower() == "orders").read_text(
        encoding="utf-8"
    )
    assert "ref('customer')" in orders_text or 'ref("customer")' in orders_text, (
        "orders model does not reference customer: " + orders_text
    )

    # The imported model files compile.
    code, output = _run(cli, ["compile"], project_dir, capsys)
    assert code == 0, "compile failed (" + repr(code) + "): " + output
    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    nodes = manifest.get("nodes", {}) if isinstance(manifest, dict) else {}
    ids = set(nodes.keys()) if isinstance(nodes, dict) else set()
    assert "entity.shop.customer" in ids, "manifest lacks customer: " + repr(sorted(ids))
    assert "entity.shop.orders" in ids, "manifest lacks orders: " + repr(sorted(ids))

    # The plan against the same database contains no steps.
    code, output = _run(cli, ["plan", "--detailed-exitcode"], project_dir, capsys)
    assert code == 0, "plan reported changes or failed (" + repr(code) + "): " + output

    plan_path = project_dir / "target" / "plan.json"
    if plan_path.is_file():
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        for steps in _collect_steps(plan):
            assert steps == [], "plan has steps: " + repr(steps)