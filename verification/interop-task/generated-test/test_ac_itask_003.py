# hotdocs-criterion: sha256:4aeeda18d19515e1a92a1ed3a502f8649080e91d83d7a1b641c28d60f594cc0d
import re
from pathlib import Path

import interop_task


SCHEMA_SQL = (
    "CREATE TABLE customer (\n"
    "    customer_id integer PRIMARY KEY,\n"
    "    name varchar(100) NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    order_id integer PRIMARY KEY,\n"
    "    customer_id integer NOT NULL,\n"
    "    amount numeric(10, 2),\n"
    "    FOREIGN KEY (customer_id) REFERENCES customer (customer_id)\n"
    ");\n"
    "\n"
    "CREATE VIEW customer_orders_v AS\n"
    "    SELECT c.customer_id, o.order_id\n"
    "    FROM customer c JOIN orders o ON o.customer_id = c.customer_id;\n"
)


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "schema.sql").write_text(SCHEMA_SQL, encoding="utf-8")


def _has_ref_customer(text):
    # YAML single-quoted scalars double embedded single quotes; normalize that.
    normalized = text.replace("''", "'")
    return re.search(r"ref\(\s*['\"]customer['\"]\s*\)", normalized) is not None


def test_import_ddl_writes_model_files_and_warns_for_view(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "shop"
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    rc = interop_task.main(
        [
            "import",
            "ddl",
            "--project-dir",
            str(project_dir),
            "--dialect",
            "postgres",
            "--out",
            "models/ddl",
            "schema.sql",
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert rc == 0, output

    warning_lines = [
        line.strip()
        for line in output.splitlines()
        if line.strip().startswith("warning:")
    ]
    assert warning_lines, "expected at least one 'warning:' line, got:\n" + output
    assert any(
        ("customer_orders_v" in line.lower()) or ("view" in line.lower())
        for line in warning_lines
    ), "expected a warning about the view, got:\n" + "\n".join(warning_lines)

    customer_file = project_dir / "models" / "ddl" / "public" / "customer.yml"
    orders_file = project_dir / "models" / "ddl" / "public" / "orders.yml"
    assert customer_file.is_file(), "missing " + str(customer_file)
    assert orders_file.is_file(), "missing " + str(orders_file)

    customer_text = customer_file.read_text(encoding="utf-8")
    assert "customer" in customer_text

    orders_text = orders_file.read_text(encoding="utf-8")
    assert "orders" in orders_text
    assert "foreign_keys" in orders_text or "references" in orders_text, orders_text
    assert _has_ref_customer(orders_text), (
        "orders model file has no foreign key referencing ref('customer'):\n"
        + orders_text
    )

    # The view is not written as an entity model file.
    assert not (
        project_dir / "models" / "ddl" / "public" / "customer_orders_v.yml"
    ).exists()