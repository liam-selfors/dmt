# hotdocs-criterion: sha256:5f6b0b66301b3e41b328a69cc31fd937ab758ea4695fe6b30af0f8e6df6c4f0d
import os

import compile_task


PROJECT_YML = (
    "name: shop\n"
    "config-version: 1\n"
    "lint: {rules: {require-fixture: warn}}\n"
)

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

MODELS_YML = (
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

FIXTURES_YML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: orphan_order\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99}\n"
    "    expect: caught\n"
    "    constraint: fk_orders_customer\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _require_fixture_lines(text):
    lines = []
    for line in text.splitlines():
        tokens = line.split()
        if len(tokens) >= 2 and tokens[1] == "require-fixture":
            lines.append(line)
    return lines


def test_ac_ctask_011_lint_require_fixture_and_fixture_error(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    d = str(tmp_path)
    _write(os.path.join(d, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(d, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(d, "models", "shop.yml"), MODELS_YML)
    fixture_file = os.path.join(d, "fixtures", "orders.yml")
    _write(fixture_file, FIXTURES_YML)

    argv = ["lint", "--project-dir", d, "--profiles-dir", d]

    capsys.readouterr()
    rc = compile_task.main(list(argv))
    captured = capsys.readouterr()
    combined = captured.out + "\n" + captured.err

    assert rc == 0, combined

    rf_lines = _require_fixture_lines(combined)
    assert any("pk_customer" in line for line in rf_lines), combined
    assert any("pk_orders" in line for line in rf_lines), combined
    assert not any("fk_orders_customer" in line for line in rf_lines), combined

    _write(fixture_file, "version: 2\nfixtures: []")

    rc2 = compile_task.main(list(argv))
    captured2 = capsys.readouterr()

    assert rc2 == 3, captured2.out + "\n" + captured2.err
    assert "fixtures/orders.yml: version must be 1" in captured2.err, captured2.err