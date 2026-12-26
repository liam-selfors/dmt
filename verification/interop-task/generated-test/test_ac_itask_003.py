# hotdocs-criterion: sha256:98a306254829e6571e52b97dc59557427ec8ba36bc67185120c91c261f5ab7da
import re
from pathlib import Path

import interop_task


SCHEMA_SQL = (
    "CREATE TABLE customer (\n"
    "    customer_id integer NOT NULL,\n"
    "    name varchar(100),\n"
    "    CONSTRAINT pk_customer PRIMARY KEY (customer_id)\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    order_id integer NOT NULL,\n"
    "    customer_id integer NOT NULL,\n"
    "    amount numeric(10, 2),\n"
    "    CONSTRAINT pk_orders PRIMARY KEY (order_id),\n"
    "    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customer (customer_id)\n"
    ");\n"
    "\n"
    "CREATE VIEW customer_orders AS\n"
    "    SELECT c.customer_id, c.name, o.order_id\n"
    "    FROM customer c JOIN orders o ON o.customer_id = c.customer_id;\n"
)


def test_ac_itask_003_import_ddl_writes_model_files_with_foreign_key(tmp_path, monkeypatch, capsys):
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
        line for line in output.splitlines() if line.strip().startswith("warning:")
    ]
    assert warning_lines, output
    assert any(
        "customer_orders" in line.lower() or "view" in line.lower()
        for line in warning_lines
    ), warning_lines

    customer_yml = project_dir / "models" / "ddl" / "public" / "customer.yml"
    orders_yml = project_dir / "models" / "ddl" / "public" / "orders.yml"
    assert customer_yml.is_file(), output
    assert orders_yml.is_file(), output

    orders_text = orders_yml.read_text(encoding="utf-8")
    assert "orders" in orders_text
    assert "references" in orders_text, orders_text
    assert re.search(
        r"ref\(\s*['\"]{1,2}customer['\"]{1,2}\s*\)", orders_text
    ), orders_text