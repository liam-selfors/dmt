# hotdocs-criterion: sha256:518942c16063fd68623b95bc7694888fc98e04b8be9491a935b59a913087e6b5
"""AC-CTASK-011: dmt lint loads constraint fixtures for require-fixture,
and a FixtureError returns 3 after printing its messages to stderr."""

import compile_task


DMT_PROJECT = (
    "name: shop\n"
    "config-version: 1\n"
    "lint: {rules: {require-fixture: warn}}\n"
)

PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

MODELS = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    description: A customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    description: An order\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)

FIXTURES = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: orphan_order\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99}\n"
    "    expect: caught\n"
    "    constraint: fk_orders_customer\n"
)


def _write_project(root):
    (root / "dmt_project.yml").write_text(DMT_PROJECT)
    (root / "profiles.yml").write_text(PROFILES)
    (root / "models").mkdir()
    (root / "models" / "shop.yml").write_text(MODELS)
    (root / "fixtures").mkdir()
    (root / "fixtures" / "orders.yml").write_text(FIXTURES)


def _require_fixture_lines(text):
    return [line for line in text.splitlines() if " require-fixture " in (" " + line + " ")]


def test_lint_require_fixture_uses_fixtures_and_fixture_error_returns_3(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    _write_project(tmp_path)
    d = str(tmp_path)

    capsys.readouterr()
    rc = compile_task.main(["lint", "--project-dir", d, "--profiles-dir", d])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)

    lines = _require_fixture_lines(out)
    assert any("pk_customer" in line for line in lines), out
    assert any("pk_orders" in line for line in lines), out
    assert not any("fk_orders_customer" in line for line in lines), out

    (tmp_path / "fixtures" / "orders.yml").write_text("version: 2\nfixtures: []")

    rc2 = compile_task.main(["lint", "--project-dir", d, "--profiles-dir", d])
    out2, err2 = capsys.readouterr()
    assert rc2 == 3, (out2, err2)
    assert "fixtures/orders.yml: version must be 1" in err2, err2