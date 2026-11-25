# hotdocs-criterion: sha256:221eda5da42036fec0bdec485686447d50d5b32ab9a29f57f0b1542142133210
import re
from pathlib import Path

import interop_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


SCHEMA_SQL = (
    "CREATE TABLE customer (\n"
    "    customer_id integer NOT NULL,\n"
    "    name varchar(100),\n"
    "    PRIMARY KEY (customer_id)\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    order_id integer NOT NULL,\n"
    "    customer_id integer NOT NULL,\n"
    "    amount numeric(10, 2),\n"
    "    PRIMARY KEY (order_id),\n"
    "    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id)"
    " REFERENCES customer (customer_id)\n"
    ");\n"
    "\n"
    "CREATE VIEW customer_orders AS\n"
    "    SELECT c.customer_id, o.order_id\n"
    "    FROM customer c JOIN orders o ON o.customer_id = c.customer_id;\n"
)


def test_import_ddl_writes_model_files_with_foreign_key(tmp_path, monkeypatch, capsys):
    project = tmp_path / "shop"
    project.mkdir()
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(project / "schema.sql", SCHEMA_SQL)

    monkeypatch.chdir(project)

    rc = interop_task.main(
        [
            "import",
            "ddl",
            "--project-dir",
            str(project),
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
        line for line in output.splitlines() if line.startswith("warning:")
    ]
    assert warning_lines, "expected a 'warning:' line for the view, got: " + repr(output)

    out_dir = project / "models" / "ddl" / "public"
    customer_yml = out_dir / "customer.yml"
    orders_yml = out_dir / "orders.yml"
    assert customer_yml.is_file(), "missing " + str(customer_yml)
    assert orders_yml.is_file(), "missing " + str(orders_yml)

    customer_text = customer_yml.read_text(encoding="utf-8")
    assert "customer" in customer_text

    orders_text = orders_yml.read_text(encoding="utf-8")
    assert "orders" in orders_text
    pattern = re.compile(r"ref\(\s*['\"]+customer['\"]+\s*\)")
    assert pattern.search(orders_text), (
        "orders.yml has no foreign key referencing ref('customer'):\n" + orders_text
    )