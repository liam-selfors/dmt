# hotdocs-criterion: sha256:3e87e0825e532e001c27182a7d5e6971b608b6896b8308c681da630c61f2ed91
"""CS-REV-003: imported comments and defaults holding template-like text
round-trip exactly through import, compile and plan, on duckdb and postgres."""

import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path

import pytest

import catalog_introspector
import connectors
import ddl_importer
import diff_engine
import interop_task
import reverse_engineer


TABLE_COMMENT = "Total {{ 7 * 7 }}"
COLUMN_COMMENT = "a {# b #}"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )


def _module_path(gen, slug):
    module_name = slug.replace("-", "_")
    flat = gen / slug / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    pkg = gen / slug / module_name / "__init__.py"
    if pkg.is_file():
        return pkg, module_name
    return None, module_name


def _existing_module(path, module_name):
    mod = sys.modules.get(module_name)
    if mod is not None and getattr(mod, "__file__", None):
        try:
            if Path(mod.__file__).resolve() == Path(path).resolve():
                return mod
        except OSError:
            pass
    return None


def _load_slug(gen, slug):
    path, module_name = _module_path(gen, slug)
    if path is None:
        return None
    mod = _existing_module(path, module_name)
    if mod is not None:
        return mod
    return load_module(str(path), module_name)


def _load_verb_owner(verb, preferred, marker):
    gen = _gen_dir()
    for slug in preferred:
        mod = _load_slug(gen, slug)
        if mod is not None and hasattr(mod, "main"):
            return mod
    for d in sorted(p for p in gen.iterdir() if p.is_dir()):
        slug = d.name
        if not slug.endswith("-task"):
            continue
        path, _ = _module_path(gen, slug)
        if path is None:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if "def main" in text and marker in text and ('"' + verb + '"') in text:
            mod = _load_slug(gen, slug)
            if mod is not None and hasattr(mod, "main"):
                return mod
    raise AssertionError("no realizing component found that owns the verb " + repr(verb))


def _write_project(project, output_yaml):
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + output_yaml,
        encoding="utf-8",
    )
    (project / "models").mkdir(exist_ok=True)


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _setup_duckdb(project):
    duckdb = pytest.importorskip("duckdb")
    db_path = str(project / "dev.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "CREATE TABLE main.item ("
            "id BIGINT PRIMARY KEY, "
            "note VARCHAR DEFAULT '{{x}}', "
            "CHECK (note <> '{%'))"
        )
        con.execute("COMMENT ON TABLE main.item IS 'Total {{ 7 * 7 }}'")
        con.execute("COMMENT ON COLUMN main.item.id IS 'a {# b #}'")
    finally:
        con.close()
    output = (
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    return "main", output, (lambda: None)


def _setup_postgres(project):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_rev_003_" + uuid.uuid4().hex[:12]
    con = psycopg.connect(dsn, autocommit=True)
    try:
        con.execute("CREATE SCHEMA " + schema)
        con.execute(
            "CREATE TABLE " + schema + ".item ("
            "id BIGINT PRIMARY KEY, "
            "note VARCHAR DEFAULT '{{x}}', "
            "CHECK (note <> '{%'))"
        )
        con.execute("COMMENT ON TABLE " + schema + ".item IS 'Total {{ 7 * 7 }}'")
        con.execute("COMMENT ON COLUMN " + schema + ".item.id IS 'a {# b #}'")
    finally:
        con.close()

    def cleanup():
        c = psycopg.connect(dsn, autocommit=True)
        try:
            c.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            c.close()

    output = (
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n"
    )
    return schema, output, cleanup


def _find_item_node(manifest):
    nodes = manifest.get("nodes", manifest) if isinstance(manifest, dict) else manifest
    candidates = nodes.items() if isinstance(nodes, dict) else (
        (n.get("unique_id"), n) for n in nodes if isinstance(n, dict)
    )
    for uid, node in candidates:
        if not isinstance(node, dict):
            continue
        uid = node.get("unique_id", uid) or ""
        if str(uid).startswith("entity.") and node.get("name") == "item":
            return node
    raise AssertionError("compiled manifest holds no entity 'item': " + repr(manifest)[:2000])


def _column(node, name):
    cols = node.get("columns")
    if isinstance(cols, dict):
        if name in cols:
            return cols[name]
        for c in cols.values():
            if isinstance(c, dict) and c.get("name") == name:
                return c
    elif isinstance(cols, list):
        for c in cols:
            if isinstance(c, dict) and c.get("name") == name:
                return c
    raise AssertionError("entity item has no column " + repr(name) + ": " + repr(cols))


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_rev_003_template_text_round_trips(adapter, tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()

    if adapter == "duckdb":
        schema, output, cleanup = _setup_duckdb(project)
    else:
        schema, output, cleanup = _setup_postgres(project)

    try:
        _write_project(project, output)

        rc_import = interop_task.main(
            ["import", "warehouse", "--schema", schema, "--out", "models/imported"]
            + _common(project)
        )
        out = capsys.readouterr()
        assert rc_import == 0, "import exited " + repr(rc_import) + ": " + out.out + out.err

        plan_mod = _load_verb_owner(
            "plan", ["plan-task", "migration-task", "deploy-task"], "detailed-exitcode"
        )
        rc_plan = plan_mod.main(["plan", "--detailed-exitcode"] + _common(project))
        out = capsys.readouterr()
        assert rc_plan == 0, "plan exited " + repr(rc_plan) + ": " + out.out + out.err

        compile_mod = _load_verb_owner("compile", ["compile-task"], "compile")
        rc_compile = compile_mod.main(["compile"] + _common(project))
        out = capsys.readouterr()
        assert rc_compile == 0, "compile exited " + repr(rc_compile) + ": " + out.out + out.err

        manifest_path = project / "target" / "manifest.json"
        assert manifest_path.is_file(), "no compiled manifest at " + str(manifest_path)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        node = _find_item_node(manifest)
        assert node.get("description") == TABLE_COMMENT
        assert _column(node, "id").get("description") == COLUMN_COMMENT
    finally:
        cleanup()