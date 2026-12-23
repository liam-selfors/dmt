# hotdocs-criterion: sha256:5fe55a344b1756961b788328c43fadec5e6a9f6b3816c578e6444005e4f84072
import json
import os

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def model_yaml(label=False, note=False, extra=False, fk_enforcement="native"):
    text = "version: 1\n"
    text += "entities:\n"
    text += "  - name: parent\n"
    text += "    columns:\n"
    text += "      - name: parent_id\n"
    text += "        type: bigint\n"
    text += "        primary_key: true\n"
    text += "      - name: kind\n"
    text += "        type: string(40)\n"
    if label:
        text += "      - name: label\n"
        text += "        type: string(40)\n"
        text += "        nullable: false\n"
        text += '        default: "' + "'x'" + '"\n'
    if note:
        text += "      - name: note\n"
        text += "        type: string\n"
        text += "        nullable: true\n"
    text += "    indexes:\n"
    text += "      - columns: [kind]\n"
    text += "  - name: child\n"
    text += "    columns:\n"
    text += "      - name: child_id\n"
    text += "        type: bigint\n"
    text += "        primary_key: true\n"
    text += "      - name: parent_id\n"
    text += "        type: bigint\n"
    if extra:
        text += "      - name: extra\n"
        text += "        type: integer\n"
        text += "        nullable: true\n"
    text += "    foreign_keys:\n"
    text += "      - name: fk_child_parent\n"
    text += "        columns: [parent_id]\n"
    text += "        references: ref('parent')\n"
    text += "        referenced_columns: [parent_id]\n"
    text += "        enforcement: " + fk_enforcement + "\n"
    return text


def write_model(project, **kwargs):
    (project / "models" / "shop.yml").write_text(model_yaml(**kwargs))


def make_project(base, name, **model_kwargs):
    project = base / name
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    profiles = "shop:\n"
    profiles += "  target: dev\n"
    profiles += "  outputs:\n"
    profiles += "    dev:\n"
    profiles += "      type: duckdb\n"
    profiles += "      path: " + json.dumps(db_path) + "\n"
    profiles += "      schema: main\n"
    (project / "profiles.yml").write_text(profiles)
    write_model(project, **model_kwargs)
    return project, db_path


def run(capsys, argv):
    capsys.readouterr()
    rc = deploy_task.main(argv)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def setup_applied(base, name, capsys, **model_kwargs):
    project, db_path = make_project(base, name, **model_kwargs)
    rc, out, err = run(capsys, ["apply", "--project-dir", str(project)])
    assert rc == 0, out + err
    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.parent (parent_id, kind) VALUES (1, 'a')")
        con.execute("INSERT INTO main.child (child_id, parent_id) VALUES (10, 1)")
    finally:
        con.close()
    return project, db_path


def columns_of(con, table):
    rows = con.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'main' AND table_name = ? ORDER BY ordinal_position",
        [table],
    ).fetchall()
    return [r[0] for r in rows]


def snapshot(db_path):
    con = duckdb.connect(db_path)
    try:
        return {
            "parent_cols": columns_of(con, "parent"),
            "child_cols": columns_of(con, "child"),
            "parent_rows": con.execute(
                "SELECT parent_id, kind FROM main.parent ORDER BY parent_id"
            ).fetchall(),
            "child_rows": con.execute(
                "SELECT child_id, parent_id FROM main.child ORDER BY child_id"
            ).fetchall(),
        }
    finally:
        con.close()


def read_plan_json(project):
    with open(os.path.join(str(project), "target", "plan.json")) as fh:
        return json.load(fh)


def e502_lines(err):
    return [line for line in err.splitlines() if "E502" in line]


PARENT_PREFIX = (
    "models/shop.yml: error E502: Cannot change main.parent: the foreign key "
    "fk_child_parent of main.child depends on it"
)
PARENT_HINT = "Set the key's enforcement to test in the model, recreate main.child without it"


def assert_parent_refusal(project, err):
    lines = e502_lines(err)
    assert len(lines) == 1, err
    assert lines[0].startswith(PARENT_PREFIX), lines[0]
    assert PARENT_HINT in lines[0], lines[0]
    data = read_plan_json(project)
    assert "steps" not in data
    refusals = data["refusals"]
    assert len(refusals) == 1, refusals
    assert refusals[0]["code"] == "E502"
    assert refusals[0]["relation_key"] == "main.parent"
    assert refusals[0]["column"] == "label"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def test_not_null_add_column_refused_and_apply_refused(tmp_path, capsys):
    project, db_path = setup_applied(tmp_path, "p1", capsys)
    before = snapshot(db_path)
    assert before["parent_rows"] == [(1, "a")]
    assert before["child_rows"] == [(10, 1)]

    write_model(project, label=True)
    rc, out, err = run(capsys, ["plan", "--project-dir", str(project)])
    assert rc == 2, out + err
    assert_parent_refusal(project, err)

    rc, out, err = run(capsys, ["apply", "--project-dir", str(project)])
    assert rc == 2, out + err
    after = snapshot(db_path)
    assert after == before
    assert "label" not in after["parent_cols"]


def test_nullable_add_column_is_not_refused(tmp_path, capsys):
    project, db_path = setup_applied(tmp_path, "p2", capsys)
    write_model(project, note=True)
    rc, out, err = run(capsys, ["plan", "--project-dir", str(project)])
    assert rc == 0, out + err
    assert e502_lines(err) == []


def test_drop_column_of_table_holding_fk_refused(tmp_path, capsys):
    project, db_path = setup_applied(tmp_path, "p3", capsys, extra=True)
    assert "extra" in snapshot(db_path)["child_cols"]

    write_model(project)
    rc, out, err = run(capsys, ["plan", "--project-dir", str(project)])
    assert rc == 2, out + err
    data = read_plan_json(project)
    assert "steps" not in data
    refusals = [r for r in data["refusals"] if r["code"] == "E502"]
    assert len(refusals) == 1, data["refusals"]
    refusal = refusals[0]
    assert refusal["relation_key"] == "main.child"
    assert refusal["column"] == "extra"
    assert refusal["message"].startswith(
        "Cannot drop main.child.extra: the table's foreign key fk_child_parent depends on it"
    ), refusal["message"]


def test_test_mode_key_still_counts_until_recreated(tmp_path, capsys):
    project, db_path = setup_applied(tmp_path, "p4", capsys)

    write_model(project, label=True, fk_enforcement="test")
    rc, out, err = run(capsys, ["plan", "--project-dir", str(project)])
    assert rc == 2, out + err
    assert_parent_refusal(project, err)

    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.child__copy AS SELECT * FROM main.child")
        con.execute("DROP TABLE main.child")
        con.execute("ALTER TABLE main.child__copy RENAME TO child")
    finally:
        con.close()

    rc, out, err = run(capsys, ["apply", "--project-dir", str(project)])
    assert rc == 0, out + err

    con = duckdb.connect(db_path)
    try:
        assert con.execute(
            "SELECT parent_id, kind FROM main.parent ORDER BY parent_id"
        ).fetchall() == [(1, "a")]
        assert con.execute(
            "SELECT child_id, parent_id FROM main.child ORDER BY child_id"
        ).fetchall() == [(10, 1)]
        assert con.execute(
            "SELECT label FROM main.parent WHERE parent_id = 1"
        ).fetchall() == [("x",)]
    finally:
        con.close()

    rc, out, err = run(
        capsys, ["plan", "--project-dir", str(project), "--detailed-exitcode"]
    )
    assert rc == 0, out + err
    data = read_plan_json(project)
    assert data.get("steps", []) == []
    assert not data.get("refusals")