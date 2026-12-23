# hotdocs-criterion: sha256:06363b2a2e8407898f65cfb9e81dbc49fbca66e00814f33e82c9ba683435d2fb
import json
import os

import duckdb
import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def get_field(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def model_yaml(child_enf, grand_enf, label=False, cycle=False):
    lines = [
        "version: 1",
        "entities:",
        "  - name: parent",
        "    columns:",
        "      - name: parent_id",
        "        type: bigint",
        "        primary_key: true",
        "  - name: child",
        "    columns:",
        "      - name: child_id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: parent_id",
        "        type: bigint",
        "    foreign_keys:",
        "      - name: fk_child_parent",
        "        columns: [parent_id]",
        "        references: ref('parent')",
        "        referenced_columns: [parent_id]",
        "        enforcement: " + child_enf,
        "  - name: grand",
        "    columns:",
        "      - name: grand_id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: child_id",
        "        type: bigint",
        "    foreign_keys:",
        "      - name: fk_grand_child",
        "        columns: [child_id]",
        "        references: ref('child')",
        "        referenced_columns: [child_id]",
        "        enforcement: " + grand_enf,
        "  - name: node",
        "    columns:",
        "      - name: node_id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: up_id",
        "        type: bigint",
    ]
    if label:
        lines += [
            "      - name: label",
            "        type: string(40)",
            "        nullable: false",
            "        default: " + json.dumps("'x'"),
        ]
    lines += [
        "    foreign_keys:",
        "      - name: fk_node_up",
        "        columns: [up_id]",
        "        references: ref('node')",
        "        referenced_columns: [node_id]",
        "        enforcement: native",
    ]
    if cycle:
        lines += [
            "  - name: a",
            "    columns:",
            "      - name: a_id",
            "        type: bigint",
            "        primary_key: true",
            "      - name: b_id",
            "        type: bigint",
            "    foreign_keys:",
            "      - name: fk_a_b",
            "        columns: [b_id]",
            "        references: ref('b')",
            "        referenced_columns: [b_id]",
            "        enforcement: native",
            "  - name: b",
            "    columns:",
            "      - name: b_id",
            "        type: bigint",
            "        primary_key: true",
            "      - name: a_id",
            "        type: bigint",
            "    foreign_keys:",
            "      - name: fk_b_a",
            "        columns: [a_id]",
            "        references: ref('a')",
            "        referenced_columns: [a_id]",
            "        enforcement: native",
        ]
    return "\n".join(lines) + "\n"


def write_model(project, text):
    with open(os.path.join(project, "models", "shop.yml"), "w") as f:
        f.write(text)


def query(db_path, sql):
    con = duckdb.connect(db_path)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def counts(db_path):
    return {
        t: query(db_path, "SELECT COUNT(*) FROM main." + t)[0][0]
        for t in ("parent", "child", "grand", "node")
    }


def test_ac_dtask_031(tmp_path, monkeypatch, capfd):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project = tmp_path / "shop"
    (project / "models").mkdir(parents=True)
    project = str(project)
    db_path = os.path.join(project, "dev.duckdb")

    with open(os.path.join(project, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )

    # Given: the project applied once, with rows
    write_model(project, model_yaml("native", "native"))
    assert deploy_task.main(["apply", "--project-dir", project]) == 0

    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.parent VALUES (1)")
        con.execute("INSERT INTO main.child VALUES (10, 1)")
        con.execute("INSERT INTO main.grand VALUES (100, 10)")
        con.execute("INSERT INTO main.node VALUES (1, NULL)")
        con.execute("INSERT INTO main.node VALUES (2, 1)")
    finally:
        con.close()
    expected_counts = {"parent": 1, "child": 1, "grand": 1, "node": 2}
    assert counts(db_path) == expected_counts

    # When: fk_child_parent's enforcement is set to test and plan runs
    write_model(project, model_yaml("test", "native"))
    capfd.readouterr()
    assert deploy_task.main(["plan", "--project-dir", project]) == 2
    out, err = capfd.readouterr()

    with open(os.path.join(project, "target", "plan.json")) as f:
        plan_json = json.load(f)
    refusals = plan_json.get("refusals") or []
    e502 = [r for r in refusals if get_field(r, "code") == "E502"]
    assert len(e502) == 1, refusals
    refusal = e502[0]
    assert field(refusal, "relation_key") == "main.child"
    message = field(refusal, "message")
    assert message.startswith(
        "Cannot change main.child: the foreign key fk_grand_child of main.grand depends on it"
    ), message
    assert "run dmt apply --select grand to rebuild main.grand without it" in message
    assert "error E502: " in (out + err)

    # And: following that advice
    write_model(project, model_yaml("test", "test"))
    assert deploy_task.main(
        ["apply", "--project-dir", project, "--select", "grand"]
    ) == 0
    assert deploy_task.main(["apply", "--project-dir", project]) == 0
    assert counts(db_path) == expected_counts

    fk_tables = {
        row[0]
        for row in query(
            db_path,
            "SELECT table_name FROM duckdb_constraints() "
            "WHERE constraint_type = 'FOREIGN KEY'",
        )
    }
    assert fk_tables == {"node"}, fk_tables

    assert deploy_task.main(
        ["plan", "--project-dir", project, "--detailed-exitcode"]
    ) == 0

    # And: with the column label added to node instead
    write_model(project, model_yaml("test", "test", label=True))
    capfd.readouterr()
    assert deploy_task.main(["plan", "--project-dir", project]) == 0
    out, err = capfd.readouterr()
    assert "E502" not in (out + err)
    with open(os.path.join(project, "target", "plan.json")) as f:
        plan_json = json.load(f)
    assert not plan_json.get("refusals")

    assert deploy_task.main(["apply", "--project-dir", project]) == 0
    assert counts(db_path)["node"] == 2
    labels = query(db_path, "SELECT label FROM main.node ORDER BY node_id")
    assert [r[0] for r in labels] == ["x", "x"]

    # And: entities a and b whose native foreign keys reference each other
    write_model(project, model_yaml("test", "test", label=True, cycle=True))
    capfd.readouterr()
    assert deploy_task.main(["plan", "--project-dir", project]) == 1
    out, err = capfd.readouterr()
    assert "foreign key cycle cannot be declared on duckdb" in err

    tables = {
        row[0].lower()
        for row in query(
            db_path,
            "SELECT table_name FROM information_schema.tables "
            "WHERE lower(table_schema) = 'main'",
        )
    }
    assert "a" not in tables
    assert "b" not in tables