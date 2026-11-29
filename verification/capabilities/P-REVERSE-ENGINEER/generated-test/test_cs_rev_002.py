# hotdocs-criterion: sha256:419658998998c13799775359a03f6e1f56acf114b281e532e2713f472174ca0d
"""CS-REV-002: `dmt import ddl --dialect postgres <file> --out models/imported`
writes model files that declare both entities and the foreign key."""

import re
from pathlib import Path

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


DDL = (
    "CREATE TABLE customer (\n"
    "    customer_id bigint PRIMARY KEY,\n"
    "    email varchar(320) NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    order_id bigint PRIMARY KEY,\n"
    "    customer_id bigint NOT NULL,\n"
    "    amount numeric(12,2),\n"
    "    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id)\n"
    "        REFERENCES customer (customer_id)\n"
    ");\n"
)


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    (project_dir / "models").mkdir(exist_ok=True)


def _declares_entity(text, name):
    pattern = (
        r"^\s*(?:-\s+)?name:\s*['\"]?"
        + re.escape(name)
        + r"['\"]?\s*$"
    )
    return re.search(pattern, text, re.MULTILINE) is not None


def _declares_fk_to(text, target):
    pattern = (
        r"^\s*(?:-\s+)?references:\s*.*ref\(\s*['\"]{1,2}"
        + re.escape(target)
        + r"['\"]{1,2}\s*\)"
    )
    return re.search(pattern, text, re.MULTILINE) is not None


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(
    tmp_path, monkeypatch, capsys
):
    project_dir = (tmp_path / "project").resolve()
    _write_project(project_dir)

    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = (ddl_dir / "shop.sql").resolve()
    ddl_file.write_text(DDL, encoding="utf-8")

    # Run from the project dir so a relative --out resolves the same either way.
    monkeypatch.chdir(project_dir)

    argv = [
        "import",
        "ddl",
        "--dialect",
        "postgres",
        str(ddl_file),
        "--out",
        "models/imported",
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = interop_task.main(argv)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, "import ddl exited " + repr(code) + ":\n" + output

    out_dir = project_dir / "models" / "imported"
    assert out_dir.is_dir(), "no output directory written:\n" + output

    files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert files, "no model files written under " + str(out_dir) + ":\n" + output

    texts = {p: p.read_text(encoding="utf-8") for p in files}

    customer_files = [p for p, t in texts.items() if _declares_entity(t, "customer")]
    orders_files = [p for p, t in texts.items() if _declares_entity(t, "orders")]

    assert customer_files, "no written model file declares entity customer: " + repr(
        {str(p): t for p, t in texts.items()}
    )
    assert orders_files, "no written model file declares entity orders: " + repr(
        {str(p): t for p, t in texts.items()}
    )

    assert any(_declares_fk_to(texts[p], "customer") for p in orders_files), (
        "the model file declaring orders has no references: ref('customer'): "
        + repr({str(p): texts[p] for p in orders_files})
    )