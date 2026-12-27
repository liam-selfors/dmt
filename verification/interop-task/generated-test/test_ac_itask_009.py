# hotdocs-criterion: sha256:2c0f8888678bdf9a4bfa9f1c31fdcb0f8637bdee64d7dbb079648929fe36cec3
import os

import interop_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: dev.duckdb\n"
    "      schema: main\n"
)

ORDERS_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "    foreign_keys:\n"
    "      - columns: [customer_id]\n"
    "        references: ref('missing_entity')\n"
)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), "w", encoding="utf-8") as fh:
        fh.write(text)


def test_ac_itask_009_unresolved_reference_fails_and_writes_nothing(tmp_path, monkeypatch, capfd):
    project = tmp_path / "shop"
    work = tmp_path / "work"
    project.mkdir()
    work.mkdir()

    _write(project / "dmt_project.yml", PROJECT_YML)
    _write(project / "profiles.yml", PROFILES_YML)
    _write(project / "models" / "orders.yml", ORDERS_YML)

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(work))

    rc = interop_task.main(["dbt", "export", "--project-dir", str(project), "--out", "dbt"])

    captured = capfd.readouterr()
    assert rc == 1
    assert "missing_entity" in captured.err
    assert not os.path.exists(os.path.join(str(work), "dbt"))
    assert not os.path.exists(os.path.join(str(project), "dbt"))