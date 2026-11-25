# hotdocs-criterion: sha256:27c0dca190a85b3074356c9af60afd3f5837772f05122aa2498fcb17c9e97090
import os
import re
from pathlib import Path

import interop_task


DDL_TEXT = (
    "CREATE TABLE customer (\n"
    "    id bigint NOT NULL,\n"
    "    name varchar(100) NOT NULL,\n"
    "    CONSTRAINT customer_pkey PRIMARY KEY (id)\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    id bigint NOT NULL,\n"
    "    customer_id bigint NOT NULL,\n"
    "    amount numeric(12,2),\n"
    "    CONSTRAINT orders_pkey PRIMARY KEY (id),\n"
    "    CONSTRAINT orders_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES customer (id)\n"
    ");\n"
)


def _write_project(project_dir):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    (project_dir / "models").mkdir(exist_ok=True)


def _entity_name_pattern(name):
    return re.compile(
        r"^\s*(?:-\s*)?name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*$",
        re.MULTILINE,
    )


def _ref_pattern(name):
    return re.compile(r"ref\(\s*['\"]" + re.escape(name) + r"['\"]\s*\)")


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, monkeypatch):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)

    ddl_file = tmp_path / "schema.sql"
    ddl_file.write_text(DDL_TEXT, encoding="utf-8")

    # Run from the project directory so a relative --out resolves the same
    # way whether the command resolves it against cwd or the project dir.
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
    assert code == 0

    out_dir = project_dir / "models" / "imported"
    assert out_dir.is_dir(), "import ddl did not create models/imported"

    yml_files = sorted(
        p for p in out_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml")
    )
    assert yml_files, "no model files were written under models/imported"

    texts = {p: p.read_text(encoding="utf-8") for p in yml_files}

    for text in texts.values():
        first = next(
            (ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")),
            "",
        )
        assert re.match(r"^version:\s*1\s*$", first.strip()), (
            "model file's first key is not version: 1: " + repr(first)
        )
        assert re.search(r"^entities:", text, re.MULTILINE)

    customer_files = [p for p, t in texts.items() if _entity_name_pattern("customer").search(t)]
    orders_files = [p for p, t in texts.items() if _entity_name_pattern("orders").search(t)]
    assert customer_files, "no written model file declares entity customer"
    assert orders_files, "no written model file declares entity orders"

    fk_found = False
    for p in orders_files:
        text = texts[p]
        if (
            re.search(r"^\s*(?:-\s*)?name:\s*['\"]?customer_id['\"]?\s*$", text, re.MULTILINE)
            and re.search(r"references:", text)
            and _ref_pattern("customer").search(text)
        ):
            fk_found = True
    assert fk_found, (
        "the orders model file does not declare the foreign key customer_id -> customer: "
        + repr({str(p): texts[p] for p in orders_files})
    )