# hotdocs-criterion: sha256:365796dd0d0c69c4f0f04f4f9ba661e2a614a3e5337b2f969aa2f658ccccb5b3
"""CS-API-008: `dmt export fastapi --check` reports drift without writing.

Given the duckdb project
When "dmt export fastapi --out <dir>/shop_api" runs, then the same
  command with --check, then "stock" is added to the product resource's
  columns and the command with --check runs again
Then the exit codes are 0, 0 and 1, the last output names models.py, and
  no file on disk changed after the first run
"""

import os
import sys
from pathlib import Path

import pytest

import api_compiler  # noqa: F401
import api_types  # noqa: F401
import export_task
import fastapi_exporter  # noqa: F401
import fastapi_models  # noqa: F401
import fastapi_routes  # noqa: F401
import fastapi_runtime  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


SHOP_YML = "\n".join([
    "version: 1",
    "entities:",
    "  - name: app_user",
    "    primary_key: [user_id]",
    "    columns:",
    "      - name: user_id",
    "        type: bigint",
    "        nullable: false",
    "      - name: handle",
    "        type: string(40)",
    "        nullable: false",
    "        unique: true",
    "      - name: email",
    "        type: string(320)",
    "        nullable: false",
    "        classification: pii",
    "      - name: is_operator",
    "        type: boolean",
    "        nullable: false",
    "  - name: category",
    "    primary_key: [code]",
    "    columns:",
    "      - name: code",
    "        type: string(20)",
    "        nullable: false",
    "      - name: name",
    "        type: string(100)",
    "        nullable: false",
    "  - name: product",
    "    primary_key: [product_id]",
    "    columns:",
    "      - name: product_id",
    "        type: bigint",
    "        nullable: false",
    "      - name: slug",
    "        type: string(80)",
    "        nullable: false",
    "        unique: true",
    "      - name: name",
    "        type: string(200)",
    "        nullable: false",
    "      - name: category",
    "        type: string(20)",
    "        nullable: false",
    "        references: \"ref('category')\"",
    "      - name: stock",
    "        type: integer",
    "        nullable: false",
    "  - name: price_reading",
    "    primary_key: [product_id, reading_date]",
    "    columns:",
    "      - name: product_id",
    "        type: bigint",
    "        nullable: false",
    "        references: \"ref('product')\"",
    "      - name: reading_date",
    "        type: date",
    "        nullable: false",
    "      - name: price",
    "        type: decimal(10,0)",
    "        nullable: false",
    "  - name: orders",
    "    primary_key: [user_id, product_id]",
    "    columns:",
    "      - name: user_id",
    "        type: bigint",
    "        nullable: false",
    "        references: \"ref('app_user')\"",
    "      - name: product_id",
    "        type: bigint",
    "        nullable: false",
    "        references: \"ref('product')\"",
    "      - name: ordered_on",
    "        type: date",
    "        nullable: false",
    "",
])

PRODUCT_COLUMNS = "columns: [slug, name, category]"
PRODUCT_COLUMNS_WITH_STOCK = "columns: [slug, name, category, stock]"

API_YML = "\n".join([
    "version: 1",
    "api:",
    "  current_user: {entity: \"ref('app_user')\"}",
    "  not_found: {app_user: unknown_user}",
    "  resources:",
    "    - entity: ref('product')",
    "      path: /products",
    "      key: slug",
    "      " + PRODUCT_COLUMNS,
    "      access: public",
    "      operations: {list: {filters: [category], sort: [slug]}, get: {}}",
    "    - entity: ref('category')",
    "      path: /categories",
    "      access: public",
    "      operations: {list: {}}",
    "    - entity: ref('price_reading')",
    "      path: \"/products/{product.slug}/prices\"",
    "      columns: [price, reading_date]",
    "      access: public",
    "      operations: {list: {sort: [-reading_date]}}",
    "    - entity: ref('app_user')",
    "      path: /users",
    "      key: handle",
    "      access: public",
    "      operations: {get: {}}",
    "  routes:",
    "    - name: order_product",
    "      method: post",
    "      path: \"/products/{product.slug}/orders\"",
    "      handler: \"shop_rules:order_product\"",
    "      lock: ref('orders')",
    "      response: Order",
    "      status: 201",
    "      refusals: {sold_out: 409, already_ordered: 409, too_many: 409}",
    "    - name: clear_out",
    "      method: post",
    "      path: \"/products/{product.slug}/clear-out\"",
    "      handler: \"shop_rules:clear_out\"",
    "      guard: \"shop_rules:is_operator\"",
    "      lock: ref('orders')",
    "      response: Stock",
    "    - name: move_product",
    "      method: post",
    "      path: \"/products/{product.slug}/category\"",
    "      handler: \"shop_rules:move_product\"",
    "      guard: \"shop_rules:is_operator\"",
    "      body: Move",
    "    - name: me",
    "      method: get",
    "      path: /me",
    "      handler: \"shop_rules:me\"",
    "      access: public",
    "      response: Me",
    "    - name: restock",
    "      method: post",
    "      path: \"/products/{product.slug}/stock\"",
    "      handler: \"shop_rules:restock\"",
    "      guard: \"shop_rules:is_operator\"",
    "      body: Restock",
    "      response: Stock",
    "  shapes:",
    "    Order: {user: string, product: string, ordered_on: date}",
    "    Restock: {amount: {type: integer, min: 1, max: 100}}",
    "    Stock: {product: string, stock: integer}",
    "    Move: {category: string(20)}",
    "    Me: {handle: {type: string, nullable: true}}",
    "",
])

SHOP_RULES = "\n".join([
    "import sqlalchemy as sa",
    "",
    "",
    "class SoldOut(Exception):",
    "    code = 'sold_out'",
    "",
    "",
    "def is_operator(user):",
    "    return user['is_operator']",
    "",
    "",
    "def _product(ctx):",
    "    return ctx.path['product']",
    "",
    "",
    "def order_product(ctx):",
    "    orders = ctx.tables['orders']",
    "    product = ctx.tables['product']",
    "    row = _product(ctx)",
    "    conn = ctx.connection",
    "    count = conn.execute(sa.select(sa.func.count()).select_from(orders)",
    "                         .where(orders.c.product_id == row['product_id'])).scalar()",
    "    mine = conn.execute(sa.select(sa.func.count()).select_from(orders)",
    "                        .where(orders.c.product_id == row['product_id'])",
    "                        .where(orders.c.user_id == ctx.user['user_id'])).scalar()",
    "    if mine:",
    "        raise ctx.refuse('already_ordered')",
    "    if count >= row['stock']:",
    "        raise SoldOut('sold out')",
    "    in_category = conn.execute(",
    "        sa.select(sa.func.count()).select_from(orders.join(product))",
    "        .where(orders.c.user_id == ctx.user['user_id'])",
    "        .where(product.c.category == row['category'])).scalar()",
    "    for limit in ctx.settings['limits']:",
    "        if limit['category'] == row['category'] and in_category >= limit['orders']:",
    "            raise ctx.refuse('too_many')",
    "    today = ctx.today()",
    "    conn.execute(orders.insert().values(user_id=ctx.user['user_id'],",
    "                                        product_id=row['product_id'],",
    "                                        ordered_on=today))",
    "    return {'user': ctx.user['handle'], 'product': row['slug'], 'ordered_on': today}",
    "",
    "",
    "def restock(ctx):",
    "    product = ctx.tables['product']",
    "    row = _product(ctx)",
    "    stock = row['stock'] + ctx.body['amount']",
    "    ctx.connection.execute(product.update()",
    "                           .where(product.c.product_id == row['product_id'])",
    "                           .values(stock=stock))",
    "    return {'product': row['slug'], 'stock': stock}",
    "",
    "",
    "def clear_out(ctx):",
    "    orders = ctx.tables['orders']",
    "    product = ctx.tables['product']",
    "    row = _product(ctx)",
    "    ctx.connection.execute(orders.delete().where(orders.c.product_id == row['product_id']))",
    "    ctx.connection.execute(product.update()",
    "                           .where(product.c.product_id == row['product_id'])",
    "                           .values(stock=0))",
    "    return {'product': row['slug'], 'stock': 0}",
    "",
    "",
    "def move_product(ctx):",
    "    product = ctx.tables['product']",
    "    row = _product(ctx)",
    "    ctx.connection.execute(product.update()",
    "                           .where(product.c.product_id == row['product_id'])",
    "                           .values(category=ctx.body['category']))",
    "    return None",
    "",
    "",
    "def me(ctx):",
    "    if ctx.user is None:",
    "        return {'handle': None}",
    "    return {'handle': ctx.user['handle']}",
    "",
])


def _write_project(root):
    project = root / "project"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(project / "dev.duckdb")) + "\n"
        "      schema: main\n",
        encoding="utf-8")
    (project / "models" / "shop.yml").write_text(SHOP_YML, encoding="utf-8")
    (project / "models" / "api.yml").write_text(API_YML, encoding="utf-8")

    rules_dir = root / "rules"
    rules_dir.mkdir()
    (rules_dir / "shop_rules.py").write_text(SHOP_RULES, encoding="utf-8")
    return project, rules_dir


def _snapshot(project, skip):
    """Map relative path -> (bytes, mtime_ns) for every file under project."""
    result = {}
    for dirpath, dirnames, filenames in os.walk(project):
        rel_dir = Path(dirpath).relative_to(project)
        dirnames[:] = [
            d for d in dirnames
            if d != "__pycache__" and (rel_dir / d).as_posix() != "target"
        ]
        for name in filenames:
            rel = (rel_dir / name).as_posix()
            if rel in skip:
                continue
            path = Path(dirpath) / name
            result[rel] = (path.read_bytes(), path.stat().st_mtime_ns)
    return result


def _run(argv, capfd):
    capfd.readouterr()
    code = export_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


def test_cs_api_008_export_check_reports_drift_without_writing(
        tmp_path, monkeypatch, capfd):
    project, rules_dir = _write_project(tmp_path)
    monkeypatch.syspath_prepend(str(rules_dir))
    monkeypatch.chdir(tmp_path)

    out_dir = project / "shop_api"
    common = ["--project-dir", str(project), "--profiles-dir", str(project)]
    export_argv = ["export", "fastapi", "--out", str(out_dir)] + common
    check_argv = ["export", "fastapi", "--out", str(out_dir), "--check"] + common

    code_first, output_first = _run(export_argv, capfd)
    assert code_first == 0, output_first
    assert (out_dir / "models.py").is_file(), output_first
    assert (out_dir / "app.py").is_file(), output_first

    skip = {"models/api.yml"}
    before = _snapshot(project, skip)
    assert any(k.startswith("shop_api/") for k in before)

    code_second, output_second = _run(check_argv, capfd)

    api_path = project / "models" / "api.yml"
    api_text = api_path.read_text(encoding="utf-8")
    assert api_text.count(PRODUCT_COLUMNS) == 1
    api_path.write_text(
        api_text.replace(PRODUCT_COLUMNS, PRODUCT_COLUMNS_WITH_STOCK),
        encoding="utf-8")

    code_third, output_third = _run(check_argv, capfd)

    assert [code_first, code_second, code_third] == [0, 0, 1], (
        output_second, output_third)
    assert "models.py" in output_third, output_third

    after = _snapshot(project, skip)
    assert sorted(after) == sorted(before)
    for rel, (content, mtime) in before.items():
        assert after[rel][0] == content, rel
        assert after[rel][1] == mtime, rel