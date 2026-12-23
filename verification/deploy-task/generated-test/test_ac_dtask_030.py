# hotdocs-criterion: sha256:f6615fb3f32425dd23a69525a8510a9c80b00d0eead4f0b076270c501740bd95
import json
import os

import duckdb
import pytest

import deploy_task


ADVICE = "run dmt apply --select child to rebuild main.child without it"
PARENT_PREFIX = (
    "models/shop.yml: error E502: Cannot change main.parent: "
    "the foreign key fk_child_parent of main.child depends on it"
)
DROP_PREFIX = (
    "Cannot drop main.child.extra: the table's foreign key fk_child_parent depends on it"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


LABEL_COL = [
    "      - name: label",
    "        type: string(40)",
    "        nullable: false",
    "        default: " + '"' + "'x'" + '"',
]
NOTE_COL = [
    "      - name: note",
    "        type: string",
    "        nullable: true",
]
EXTRA_COL = [
    "      - name: extra",
    "        type: integer",
    "        nullable: true",
]


def model_yaml(parent_extra=(), child_extra=(), fk_enforcement="native", with_owner=False):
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
    lines += list(parent_extra)
    lines += [
        "    indexes:",
        "      - columns: [kind]",
    ]
    if with_owner:
        lines += [
            "  - name: owner",
            "    columns:",
            "      - name: owner_id",
            "        type: bigint",
            "        primary_key: true",
        ]
    lines += [
        "  - name: child",
        "    columns:",
        "      - name: child_id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: parent_id",
        "        type: bigint",
    ]
    if with_owner:
        lines += [
            "      - name: owner_id",
            "        type: bigint",
        ]
    lines += list(child_extra)
    lines += [
        "    foreign_keys:",
        "      - name: fk_child_parent",
        "        columns: [parent_id]",
        "        references: ref('parent')",
        "        referenced_columns: [parent_id]",
        "        enforcement: " + fk_enforcement,
    ]
    if with_owner:
        lines += [
            "      - name: fk_child_owner",
            "        columns: [owner_id]",
            "        references: ref('owner')",
            "        referenced_columns: [owner_id]",
            "        enforcement: native",
        ]
    return "\n".join(lines) + "\n"


class Project:
    def __init__(self, root):
        self.root = root
        self.dir = str(root)
        self.db = str(root / "dev.duckdb")
        (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
        (root / "profiles.yml").write_text(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(self.db) + "\n"
            "      schema: main\n"
        )
        (root / "models").mkdir()

    def write_model(self, **kw):
        (self.root / "models" / "shop.yml").write_text(model_yaml(**kw))

    def run(self, *args):
        return deploy_task.main(list(args[:1]) + ["--project-dir", self.dir] + list(args[1:]))

    def plan_json(self):
        with open(os.path.join(self.dir, "target", "plan.json")) as f:
            return json.load(f)

    def query(self, sql, params=None):
        con = duckdb.connect(self.db)
        try:
            return con.execute(sql, params or []).fetchall()
        finally:
            con.close()

    def execute(self, sql):
        con = duckdb.connect(self.db)
        try:
            con.execute(sql)
        finally:
            con.close()

    def columns(self, table):
        return [
            r[0]
            for r in self.query(
                "SELECT column_name FROM duckdb_columns() "
                "WHERE schema_name = 'main' AND table_name = ? ORDER BY column_index",
                [table],
            )
        ]

    def child_fks(self):
        return self.query(
            "SELECT constraint_text FROM duckdb_constraints() "
            "WHERE schema_name = 'main' AND table_name = 'child' "
            "AND constraint_type = 'FOREIGN KEY'"
        )


def make_project(tmp_path, monkeypatch, with_owner=False):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    p = Project(tmp_path)
    p.write_model(with_owner=with_owner)
    assert p.run("apply") == 0
    p.execute("INSERT INTO main.parent (parent_id, kind) VALUES (1, 'a')")
    if with_owner:
        p.execute("INSERT INTO main.owner (owner_id) VALUES (7)")
        p.execute("INSERT INTO main.child (child_id, parent_id, owner_id) VALUES (10, 1, 7)")
    else:
        p.execute("INSERT INTO main.child (child_id, parent_id) VALUES (10, 1)")
    return p


def e502_lines(err):
    return [line for line in err.splitlines() if "E502" in line]


def assert_label_refusal(p, capsys):
    capsys.readouterr()
    assert p.run("plan") == 2
    err = capsys.readouterr().err
    lines = e502_lines(err)
    assert len(lines) == 1, err
    assert lines[0].startswith(PARENT_PREFIX), lines[0]
    assert ADVICE in lines[0], lines[0]
    pj = p.plan_json()
    assert "steps" not in pj
    refusals = pj["refusals"]
    assert len(refusals) == 1
    r = refusals[0]
    assert r["code"] == "E502"
    assert r["relation_key"] == "main.parent"
    assert r["column"] == "label"


def test_add_column_to_referenced_table_is_refused(tmp_path, monkeypatch, capsys):
    p = make_project(tmp_path, monkeypatch)
    p.write_model(parent_extra=LABEL_COL)
    assert_label_refusal(p, capsys)

    capsys.readouterr()
    assert p.run("apply") == 2
    assert p.columns("parent") == ["parent_id", "kind"]
    assert p.columns("child") == ["child_id", "parent_id"]
    assert sorted(p.query("SELECT parent_id, kind FROM main.parent")) == [(1, "a")]
    assert sorted(p.query("SELECT child_id, parent_id FROM main.child")) == [(10, 1)]


def test_nullable_add_column_is_not_refused(tmp_path, monkeypatch):
    p = make_project(tmp_path, monkeypatch)
    p.write_model(parent_extra=NOTE_COL)
    assert p.run("plan") == 0


def test_drop_column_of_table_holding_fk(tmp_path, monkeypatch, capsys):
    p = make_project(tmp_path, monkeypatch)
    p.write_model(child_extra=EXTRA_COL)
    assert p.run("apply") == 0
    assert "extra" in p.columns("child")

    p.write_model()
    capsys.readouterr()
    assert p.run("plan") == 2
    pj = p.plan_json()
    assert "steps" not in pj
    refusals = pj["refusals"]
    assert len(refusals) == 1
    r = refusals[0]
    assert r["code"] == "E502"
    assert r["relation_key"] == "main.child"
    assert r["column"] == "extra"
    assert r["message"].startswith(DROP_PREFIX), r["message"]

    p.write_model(fk_enforcement="test")
    assert p.run("plan") == 0
    assert p.run("apply", "--allow-destructive") == 0
    assert "extra" not in p.columns("child")
    assert sorted(p.query("SELECT child_id, parent_id FROM main.child")) == [(10, 1)]


def test_following_advice_rebuilds_child_then_parent(tmp_path, monkeypatch, capsys):
    p = make_project(tmp_path, monkeypatch)
    p.write_model(parent_extra=LABEL_COL, fk_enforcement="test")
    assert_label_refusal(p, capsys)

    assert p.run("apply", "--select", "child") == 0
    assert sorted(p.query("SELECT child_id, parent_id FROM main.child")) == [(10, 1)]
    assert p.child_fks() == []

    assert p.run("apply") == 0
    assert p.query("SELECT label FROM main.parent WHERE parent_id = 1") == [("x",)]

    assert p.run("plan", "--detailed-exitcode") == 0
    assert p.plan_json().get("steps") == []


def test_second_native_fk_is_kept(tmp_path, monkeypatch):
    p = make_project(tmp_path, monkeypatch, with_owner=True)
    p.write_model(parent_extra=LABEL_COL, fk_enforcement="test", with_owner=True)

    assert p.run("apply", "--select", "child") == 0
    assert p.run("apply") == 0
    assert p.run("plan", "--detailed-exitcode") == 0
    assert p.plan_json().get("steps") == []

    fks = p.child_fks()
    assert len(fks) == 1, fks
    text = str(fks[0][0]).lower()
    assert "owner" in text
    assert "references parent" not in text

    with pytest.raises(Exception) as exc:
        p.execute(
            "INSERT INTO main.child (child_id, parent_id, owner_id) VALUES (11, 1, 99)"
        )
    assert "foreign key" in str(exc.value).lower()