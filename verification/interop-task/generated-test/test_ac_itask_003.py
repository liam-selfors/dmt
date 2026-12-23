# hotdocs-criterion: sha256:5498037f5f535eb6a403196e051a2a4b8a413a397d4d55376855ce5d9e1e17c8
"""AC-ITASK-003: `dmt import ddl` imports tables, warns about a view, and writes
model files whose orders entity has a foreign key to ref('customer')."""

import re
from pathlib import Path

import interop_task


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
    "    FOREIGN KEY (customer_id) REFERENCES customer (customer_id)\n"
    ");\n"
    "\n"
    "CREATE VIEW customer_view AS SELECT customer_id, name FROM customer;\n"
)


REF_CUSTOMER = re.compile(r"ref\(\s*(''|'|\")customer\1\s*\)")


def test_ac_itask_003_import_ddl_writes_models_and_warns_for_view(tmp_path, capsys, monkeypatch):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "schema.sql").write_text(SCHEMA_SQL, encoding="utf-8")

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
        line for line in output.splitlines() if line.startswith("warning:")
    ]
    assert warning_lines, "expected a 'warning:' line, got:\n" + output
    assert any("view" in line.lower() for line in warning_lines), (
        "expected a 'warning:' line for the view, got:\n" + output
    )

    customer_yml = project_dir / "models" / "ddl" / "public" / "customer.yml"
    orders_yml = project_dir / "models" / "ddl" / "public" / "orders.yml"
    assert customer_yml.is_file(), "missing " + str(customer_yml)
    assert orders_yml.is_file(), "missing " + str(orders_yml)

    customer_text = customer_yml.read_text(encoding="utf-8")
    assert "customer" in customer_text

    orders_text = orders_yml.read_text(encoding="utf-8")
    assert "orders" in orders_text
    assert "references" in orders_text, orders_text
    assert REF_CUSTOMER.search(orders_text), (
        "orders.yml has no foreign key referencing ref('customer'):\n" + orders_text
    )

    # The view is not written as a model file.
    assert not (project_dir / "models" / "ddl" / "public" / "customer_view.yml").exists()