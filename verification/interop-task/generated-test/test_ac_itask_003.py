# hotdocs-criterion: sha256:9f0bf722e40e120353b81ba0bb83e65c0ad5f28e86698ec5806ac6c626bc08c5
import os

import interop_task


SQL = (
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
    "CREATE VIEW v_orders AS SELECT order_id, amount FROM orders;\n"
)


def _write_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "schema.sql"), "w", encoding="utf-8") as fh:
        fh.write(SQL)


def test_ac_itask_003_import_ddl_writes_model_files_and_warns_for_view(tmp_path, monkeypatch, capsys):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    rc = interop_task.main([
        "import", "ddl",
        "--project-dir", project_dir,
        "--dialect", "postgres",
        "--out", "models/ddl",
        "schema.sql",
    ])

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert rc == 0, output

    warning_lines = [
        line for line in output.splitlines() if line.strip().startswith("warning:")
    ]
    assert warning_lines, "expected a 'warning:' line, got: " + repr(output)
    view_warnings = [
        line for line in warning_lines
        if "v_orders" in line.lower() or "view" in line.lower()
    ]
    assert view_warnings, "expected a warning about the view, got: " + repr(warning_lines)

    customer_path = os.path.join(project_dir, "models", "ddl", "public", "customer.yml")
    orders_path = os.path.join(project_dir, "models", "ddl", "public", "orders.yml")
    assert os.path.isfile(customer_path), customer_path
    assert os.path.isfile(orders_path), orders_path

    with open(customer_path, encoding="utf-8") as fh:
        customer_text = fh.read()
    with open(orders_path, encoding="utf-8") as fh:
        orders_text = fh.read()

    assert "customer" in customer_text
    assert "orders" in orders_text

    ref_forms = (
        "ref('customer')",
        "ref(''customer'')",
        'ref("customer")',
        'ref(\\"customer\\")',
    )
    assert any(form in orders_text for form in ref_forms), (
        "orders.yml has no foreign key referencing ref('customer'):\n" + orders_text
    )
    assert "foreign_keys" in orders_text or "references" in orders_text, orders_text