# hotdocs-criterion: sha256:abc9d6b354222f6d79782c2aa1affd9e053fb09f8a976c6a4164502d1fb6b029
"""AC-DTASK-030 (R-DTASK-016): on DuckDB, a plan that changes a table a native
foreign key depends on is refused with E502, and following the advice of the
refusal lets the change go through."""

import json
import os

import duckdb
import pytest

import deploy_task


PARENT_PREFIX = (
    "models/shop.yml: error E502: Cannot change main.parent: the foreign key "
    "fk_child_parent of main.child depends on it"
)
PARENT_ADVICE = "run dmt apply --select child to rebuild main.child without it"
DROP_PREFIX = (
    "Cannot drop main.child.extra: the table's foreign key fk_child_parent "
    "depends on it"
)

LABEL_COLUMN = [
    "      - name: label",
    "        type: string(40)",
    "        nullable: false",
    "        default: \"'x'\"",
]
NOTE_COLUMN = [
    "      - name: note",
    "        type: string",
    "        nullable: true",
]
EXTRA_COLUMN = [
    "      - name: extra",
    "        type: integer",
    "        nullable: true",
]


def model_yaml(parent_extra=None, child_extra=None, fk_enforcement="native"):
    lines = [
        "version: 1",
        "entities:",
        "  - name: parent",
        "    columns:",
        "      - name: parent_id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: kind",
        "        type: string(40)",
    ]
    lines += list(parent_extra or [])
    lines += [
        "    indexes:",
        "      - columns: [kind]",
        "  - name: child",
        "    columns:",
        "      - name: child_id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: parent_id",
        "        type: bigint",
    ]
    lines += list(child_extra or [])
    lines += [
        "    foreign_keys:",
        "      - name: fk_child_parent",
        "        columns: [parent_id]",
        "        references: \"ref('parent')\"",
        "        enforcement: " + fk_enforcement,
    ]
    return "\n".join(lines) + "\n"


def write_model(project, **kwargs):
    (project / "models" / "shop.yml").write_text(model_yaml(**kwargs))


def db_path(project):
    return str(project / "dev.duckdb")


def query(project, sql):
    con = duckdb.connect(db_path(project))
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def execute(project, statements):
    con = duckdb.connect(db_path(project))
    try:
        for sql in statements:
            con.execute(sql)
    finally:
        con.close()


def columns_of(project, table):
    rows = query(
        project,
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'main' AND table_name = '" + table + "' "
        "ORDER BY ordinal_position",
    )
    return [r[0] for r in rows]


def read_plan_json(project):
    with open(project / "target" / "plan.json", encoding="utf-8") as fh:
        return json.load(fh)


def run(capfd, argv):
    capfd.readouterr()
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out, err


def e502_lines(err):
    return [line for line in err.splitlines() if "E502" in line]


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    proj = tmp_path / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path(proj)) + "\n"
        "      schema: main\n"
    )
    write_model(proj)
    monkeypatch.chdir(tmp_path)
    assert deploy_task.main(["apply", "--project-dir", str(proj)]) == 0
    execute(
        proj,
        [
            "INSERT INTO main.parent VALUES (1, 'a')",
            "INSERT INTO main.child VALUES (10, 1)",
        ],
    )
    return proj


def assert_parent_refusal(err, project):
    lines = e502_lines(err)
    assert len(lines) == 1, err
    assert lines[0].startswith(PARENT_PREFIX), lines[0]
    assert PARENT_ADVICE in lines[0], lines[0]
    plan = read_plan_json(project)
    assert "steps" not in plan
    refusals = plan["refusals"]
    assert len(refusals) == 1, refusals
    assert refusals[0]["code"] == "E502"
    assert refusals[0]["relation_key"] == "main.parent"
    assert refusals[0]["column"] == "label"


def test_adding_not_null_column_to_referenced_table_is_refused(project, capfd):
    d = str(project)
    write_model(project, parent_extra=LABEL_COLUMN)

    code, _, err = run(capfd, ["plan", "--project-dir", d])
    assert code == 2, err
    assert_parent_refusal(err, project)

    code, _, err = run(capfd, ["apply", "--project-dir", d])
    assert code == 2, err
    assert columns_of(project, "parent") == ["parent_id", "kind"]
    assert columns_of(project, "child") == ["child_id", "parent_id"]
    assert query(project, "SELECT parent_id, kind FROM main.parent") == [(1, "a")]
    assert query(project, "SELECT child_id, parent_id FROM main.child") == [(10, 1)]


def test_adding_nullable_column_to_referenced_table_is_planned(project, capfd):
    write_model(project, parent_extra=NOTE_COLUMN)
    code, _, err = run(capfd, ["plan", "--project-dir", str(project)])
    assert code == 0, err


def test_dropping_column_of_table_holding_foreign_key(project, capfd):
    d = str(project)
    write_model(project, child_extra=EXTRA_COLUMN)
    code, _, err = run(capfd, ["apply", "--project-dir", d])
    assert code == 0, err
    assert "extra" in columns_of(project, "child")

    write_model(project)
    code, _, err = run(capfd, ["plan", "--project-dir", d])
    assert code == 2, err
    plan = read_plan_json(project)
    assert "steps" not in plan
    refusals = plan["refusals"]
    assert len(refusals) == 1, refusals
    assert refusals[0]["code"] == "E502"
    assert refusals[0]["relation_key"] == "main.child"
    assert refusals[0]["column"] == "extra"
    assert refusals[0]["message"].startswith(DROP_PREFIX), refusals[0]["message"]

    write_model(project, fk_enforcement="test")
    code, _, err = run(capfd, ["plan", "--project-dir", d])
    assert code == 0, err

    code, _, err = run(capfd, ["apply", "--project-dir", d, "--allow-destructive"])
    assert code == 0, err
    assert query(project, "SELECT child_id, parent_id FROM main.child") == [(10, 1)]
    assert "extra" not in columns_of(project, "child")


def test_following_advice_rebuilds_child_then_parent_change_applies(project, capfd):
    d = str(project)
    write_model(project, parent_extra=LABEL_COLUMN, fk_enforcement="test")

    code, _, err = run(capfd, ["plan", "--project-dir", d])
    assert code == 2, err
    assert_parent_refusal(err, project)

    code, _, err = run(capfd, ["apply", "--project-dir", d, "--select", "child"])
    assert code == 0, err
    assert query(project, "SELECT child_id, parent_id FROM main.child") == [(10, 1)]
    fks = query(
        project,
        "SELECT count(*) FROM duckdb_constraints() "
        "WHERE constraint_type = 'FOREIGN KEY'",
    )
    assert fks == [(0,)]

    code, _, err = run(capfd, ["apply", "--project-dir", d])
    assert code == 0, err
    assert query(project, "SELECT parent_id, kind, label FROM main.parent") == [
        (1, "a", "x")
    ]

    code, _, err = run(capfd, ["plan", "--project-dir", d, "--detailed-exitcode"])
    assert code == 0, err
    plan = read_plan_json(project)
    assert not plan.get("refusals")
    assert plan.get("steps", []) == []