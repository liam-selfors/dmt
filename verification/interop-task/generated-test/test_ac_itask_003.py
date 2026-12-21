# hotdocs-criterion: sha256:e74153c51b213d86af3685e5f638c80712caffdcf017a794ebac91296e079a39
"""AC-ITASK-003: `dmt import ddl` imports tables from a DDL file, warns on the view,
and writes model files whose orders entity has a foreign key to ref('customer')."""

import re

import interop_task


DDL = (
    "CREATE TABLE customer (\n"
    "    customer_id integer NOT NULL,\n"
    "    name varchar(100) NOT NULL,\n"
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
    "CREATE VIEW order_summary AS\n"
    "SELECT customer_id, count(*) AS order_count\n"
    "FROM orders\n"
    "GROUP BY customer_id;\n"
)

REF_CUSTOMER = re.compile(r"ref\(\s*['\"]customer['\"]\s*\)")


def test_import_ddl_writes_models_with_foreign_key_and_warns_on_view(tmp_path, monkeypatch, capsys):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n", encoding="utf-8")
    (project / "schema.sql").write_text(DDL, encoding="utf-8")

    # FILE is given relative; run from the project directory so it resolves either way.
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

    warning_lines = [line for line in output.splitlines() if line.startswith("warning:")]
    assert warning_lines, "expected at least one 'warning:' line, got:\n" + output
    assert any(
        "view" in line.lower() or "order_summary" in line.lower() for line in warning_lines
    ), "expected a 'warning:' line about the view, got:\n" + "\n".join(warning_lines)

    customer_file = project / "models" / "ddl" / "public" / "customer.yml"
    orders_file = project / "models" / "ddl" / "public" / "orders.yml"
    assert customer_file.is_file(), "missing " + str(customer_file)
    assert orders_file.is_file(), "missing " + str(orders_file)

    customer_text = customer_file.read_text(encoding="utf-8")
    orders_text = orders_file.read_text(encoding="utf-8")

    assert re.search(r"name:\s*['\"]?customer['\"]?\s*$", customer_text, re.MULTILINE), customer_text
    assert re.search(r"name:\s*['\"]?orders['\"]?\s*$", orders_text, re.MULTILINE), orders_text

    assert REF_CUSTOMER.search(orders_text), (
        "orders.yml has no foreign key referencing ref('customer'):\n" + orders_text
    )

    # The view must not have become a model file.
    assert not (project / "models" / "ddl" / "public" / "order_summary.yml").exists()