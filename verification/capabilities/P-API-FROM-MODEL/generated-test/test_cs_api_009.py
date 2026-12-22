# hotdocs-criterion: sha256:365faa332a01e49b130a7c2fd545a7e3b779af322654fb63e7aa2a75366aa902
"""CS-API-009: dmt compile checks the api section of a model file.

Given the duckdb project without shop_rules.py on sys.path
When "dmt compile" runs, then the product resource's columns name
  "colour" and "dmt compile" runs again, then instead current_user is
  removed from the api section and it runs again, then instead the
  app_user resource's key becomes email and it runs again
Then the first exits 0, and the other three exit 1 with an error at a
  line of models/api.yml, the second naming "colour", the third naming
  the order_product route and the fourth naming "email", which is
  classified and not listed in that resource's columns
"""

import importlib.util
import re
import sys
from pathlib import Path

import api_compiler
import api_types
import export_task
import fastapi_exporter
import fastapi_models
import fastapi_routes
import fastapi_runtime


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _compile_task():
    existing = sys.modules.get("compile_task")
    gen = next(p for p in Path(api_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / "compile-task"
    flat = base / "compile_task.py"
    path = flat if flat.is_file() else base / "compile_task" / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "compile_task")


SHOP_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: app_user\n"
    "    columns:\n"
    "      - name: user_id\n"
    "        type: bigint\n"
    "      - name: handle\n"
    "        type: string(40)\n"
    "        nullable: false\n"
    "        unique: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "        nullable: false\n"
    "        classification: pii\n"
    "      - name: is_operator\n"
    "        type: boolean\n"
    "        nullable: false\n"
    "    primary_key: [user_id]\n"
    "  - name: category\n"
    "    columns:\n"
    "      - name: code\n"
    "        type: string(20)\n"
    "      - name: name\n"
    "        type: string(100)\n"
    "        nullable: false\n"
    "    primary_key: [code]\n"
    "  - name: product\n"
    "    columns:\n"
    "      - name: product_id\n"
    "        type: bigint\n"
    "      - name: slug\n"
    "        type: string(80)\n"
    "        nullable: false\n"
    "        unique: true\n"
    "      - name: name\n"
    "        type: string(200)\n"
    "        nullable: false\n"
    "      - name: category\n"
    "        type: string(20)\n"
    "        nullable: false\n"
    "        references: \"ref('category')\"\n"
    "      - name: stock\n"
    "        type: integer\n"
    "        nullable: false\n"
    "    primary_key: [product_id]\n"
    "  - name: price_reading\n"
    "    columns:\n"
    "      - name: product_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('product')\"\n"
    "      - name: reading_date\n"
    "        type: date\n"
    "        nullable: false\n"
    "      - name: price\n"
    "        type: decimal(10,0)\n"
    "        nullable: false\n"
    "    primary_key: [product_id, reading_date]\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: user_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('app_user')\"\n"
    "      - name: product_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('product')\"\n"
    "      - name: ordered_on\n"
    "        type: date\n"
    "        nullable: false\n"
    "    primary_key: [user_id, product_id]\n"
)

CURRENT_USER_LINE = "  current_user: {entity: \"ref('app_user')\"}\n"
PRODUCT_COLUMNS_LINE = "    columns: [slug, name, category]\n"
APP_USER_KEY_LINE = "    key: handle\n"

API_YML = (
    "version: 1\n"
    "api:\n"
    + CURRENT_USER_LINE
    + "  not_found: {app_user: unknown_user}\n"
    "  resources:\n"
    "    - entity: ref('product')\n"
    "      path: /products\n"
    "      key: slug\n"
    "      columns: [slug, name, category]\n"
    "      access: public\n"
    "      operations: {list: {filters: [category], sort: [slug]}, get: {}}\n"
    "    - entity: ref('category')\n"
    "      path: /categories\n"
    "      access: public\n"
    "      operations: {list: {}}\n"
    "    - entity: ref('price_reading')\n"
    "      path: \"/products/{product.slug}/prices\"\n"
    "      columns: [price, reading_date]\n"
    "      access: public\n"
    "      operations: {list: {sort: [-reading_date]}}\n"
    "    - entity: ref('app_user')\n"
    "      path: /users\n"
    "      key: handle\n"
    "      access: public\n"
    "      operations: {get: {}}\n"
    "  routes:\n"
    "    - name: order_product\n"
    "      method: post\n"
    "      path: \"/products/{product.slug}/orders\"\n"
    "      handler: \"shop_rules:order_product\"\n"
    "      lock: ref('orders')\n"
    "      response: Order\n"
    "      status: 201\n"
    "      refusals: {sold_out: 409, already_ordered: 409, too_many: 409}\n"
    "    - name: clear_out\n"
    "      method: post\n"
    "      path: \"/products/{product.slug}/clear-out\"\n"
    "      handler: \"shop_rules:clear_out\"\n"
    "      guard: \"shop_rules:is_operator\"\n"
    "      lock: ref('orders')\n"
    "      response: Stock\n"
    "    - name: move_product\n"
    "      method: post\n"
    "      path: \"/products/{product.slug}/category\"\n"
    "      handler: \"shop_rules:move_product\"\n"
    "      guard: \"shop_rules:is_operator\"\n"
    "      body: Move\n"
    "    - name: me\n"
    "      method: get\n"
    "      path: /me\n"
    "      handler: \"shop_rules:me\"\n"
    "      access: public\n"
    "      response: Me\n"
    "    - name: restock\n"
    "      method: post\n"
    "      path: \"/products/{product.slug}/stock\"\n"
    "      handler: \"shop_rules:restock\"\n"
    "      guard: \"shop_rules:is_operator\"\n"
    "      body: Restock\n"
    "      response: Stock\n"
    "  shapes:\n"
    "    Order: {user: string, product: string, ordered_on: date}\n"
    "    Restock: {amount: {type: integer, min: 1, max: 100}}\n"
    "    Stock: {product: string, stock: integer}\n"
    "    Move: {category: string(20)}\n"
    "    Me: {handle: {type: string, nullable: true}}\n"
)


def _variant_colour():
    old = "      columns: [slug, name, category]\n"
    assert API_YML.count(old) == 1
    return API_YML.replace(old, "      columns: [slug, name, category, colour]\n")


def _variant_no_current_user():
    assert API_YML.count(CURRENT_USER_LINE) == 1
    return API_YML.replace(CURRENT_USER_LINE, "")


def _variant_email_key():
    old = (
        "    - entity: ref('app_user')\n"
        "      path: /users\n"
        "      key: handle\n"
    )
    new = (
        "    - entity: ref('app_user')\n"
        "      path: /users\n"
        "      key: email\n"
    )
    assert API_YML.count(old) == 1
    return API_YML.replace(old, new)


def _make_project(root):
    project = root / "project"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str((project / "dev.duckdb").resolve())
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "models" / "shop.yml").write_text(SHOP_YML)
    (project / "models" / "api.yml").write_text(API_YML)
    return project


def _run_compile(compile_task, project, capsys):
    capsys.readouterr()
    code = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    out = capsys.readouterr()
    return code, out.out + out.err


LINE_RE = re.compile(r"models[/\\]api\.yml\D{0,12}\d+")


def test_cs_api_009_compile_checks_the_api_section(tmp_path, monkeypatch, capsys):
    # shop_rules.py is nowhere on sys.path and not importable.
    monkeypatch.delitem(sys.modules, "shop_rules", raising=False)
    assert importlib.util.find_spec("shop_rules") is None

    compile_task = _compile_task()
    project = _make_project(tmp_path)
    api_file = project / "models" / "api.yml"

    code, output = _run_compile(compile_task, project, capsys)
    assert code == 0, output

    # Second run: an unknown column "colour" in the product resource.
    api_file.write_text(_variant_colour())
    code, output = _run_compile(compile_task, project, capsys)
    assert code == 1, output
    assert LINE_RE.search(output), output
    assert "colour" in output, output

    # Third run: no current_user, so signed-in routes cannot be checked.
    api_file.write_text(_variant_no_current_user())
    code, output = _run_compile(compile_task, project, capsys)
    assert code == 1, output
    assert LINE_RE.search(output), output
    assert "order_product" in output, output

    # Fourth run: app_user keyed by email, classified and not listed.
    api_file.write_text(_variant_email_key())
    code, output = _run_compile(compile_task, project, capsys)
    assert code == 1, output
    assert LINE_RE.search(output), output
    assert "email" in output, output