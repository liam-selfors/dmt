"""deploy-task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import re
import sys
import time

VERBS = ("debug", "plan", "apply", "test", "unlock")

_USAGE = "usage: dmt {debug,plan,apply,test,unlock} ...\n"

_HELP = {
    "select": "Include the entities these selectors match (repeatable)",
    "exclude": "Leave out the entities these selectors match (repeatable)",
    "state": "Read the previous manifest from DIR/manifest.json instead of the audit table",
    "offline": "Plan against an empty catalog without connecting",
    "detailed_exitcode": "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)",
    "preflight": "Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do",
    "skip_convergence_check": "Do not re-plan after a successful apply to confirm nothing is left to change",
    "allow_destructive": "Allow steps that drop or rebuild objects or narrow types",
    "plan": "Apply this saved plan.json, refused when it is stale",
    "break_lock": "Release a stale deploy lock before applying",
    "all": "Also test constraints the target enforces natively, and NOT NULL columns",
    "sample_size": "Violating rows to report per failing test (default: 5)",
    "fixtures": "Run the project's constraint fixtures instead of the integrity tests",
}

_EXIT_BY_NAME = {
    "ConfigError": 3,
    "SelectorError": 3,
    "ConnectionFailed": 4,
    "PolicyRefused": 2,
    "LockHeld": 2,
}

_SECRET_PARTS = ("password", "passphrase", "secret", "token", "keyfile_json", "private_key", "dsn")

_BLOCKING_KINDS = (
    "rebuild_table",
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
)


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return ""
        here = parent


def _load(slug, name, repo_root):
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    is_pkg = False
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        is_pkg = True
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    if is_pkg:
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Deps:
    def __init__(self, repo_root):
        self.repo_root = repo_root
        self._mods = {}

    def __call__(self, name):
        if name not in self._mods:
            self._mods[name] = _load(name.replace("_", "-"), name, self.repo_root)
        return self._mods[name]


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


def _exit_code(exc):
    for cls in type(exc).__mro__:
        if cls.__name__ in _EXIT_BY_NAME:
            return _EXIT_BY_NAME[cls.__name__]
    return 1


def _is_named(exc, *names):
    return any(cls.__name__ in names for cls in type(exc).__mro__)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _ParseExit(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("{}: error: {}\n".format(self.prog, message))
        raise _ParseExit(3)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParseExit(3 if status else 0)


def _positive_int(text):
    if not re.fullmatch(r"[0-9]+", text) or int(text) < 1:
        raise argparse.ArgumentTypeError("must be a positive integer: {!r}".format(text))
    return int(text)


def _build_parser(verb, compile_task):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    compile_task.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", dest="select", nargs="+", action="extend",
                       default=None, metavar="S", help=_HELP["select"])
        p.add_argument("--exclude", dest="exclude", nargs="+", action="extend",
                       default=None, metavar="S", help=_HELP["exclude"])
    if verb in ("plan", "apply"):
        p.add_argument("--state", dest="state", default=None, metavar="DIR", help=_HELP["state"])
    if verb == "plan":
        p.add_argument("--offline", dest="offline", action="store_true", help=_HELP["offline"])
        p.add_argument("--detailed-exitcode", dest="detailed_exitcode", action="store_true",
                       help=_HELP["detailed_exitcode"])
        p.add_argument("--preflight", dest="preflight", action="store_true", help=_HELP["preflight"])
        p.add_argument("--sample-size", dest="sample_size", type=_positive_int, default=None,
                       metavar="N", help=_HELP["sample_size"])
    if verb == "apply":
        p.add_argument("--allow-destructive", dest="allow_destructive", action="store_true",
                       help=_HELP["allow_destructive"])
        p.add_argument("--plan", dest="plan_file", default=None, metavar="FILE", help=_HELP["plan"])
        p.add_argument("--break-lock", dest="break_lock", action="store_true", help=_HELP["break_lock"])
        p.add_argument("--preflight", dest="preflight", action="store_true", help=_HELP["preflight"])
        p.add_argument("--sample-size", dest="sample_size", type=_positive_int, default=None,
                       metavar="N", help=_HELP["sample_size"])
        p.add_argument("--skip-convergence-check", dest="skip_convergence_check", action="store_true",
                       help=_HELP["skip_convergence_check"])
    if verb == "test":
        p.add_argument("--all", dest="all_tests", action="store_true", help=_HELP["all"])
        p.add_argument("--sample-size", dest="sample_size", type=_positive_int, default=None,
                       metavar="N", help=_HELP["sample_size"])
        p.add_argument("--fixtures", dest="fixtures", action="store_true", help=_HELP["fixtures"])
    return p


# ---------------------------------------------------------------------------
# Library
# ---------------------------------------------------------------------------

def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in VERBS:
        sys.stderr.write(_USAGE)
        return 3
    verb = argv[0]
    deps = _Deps(repo_root)
    try:
        parser = _build_parser(verb, deps("compile_task"))
        try:
            args = parser.parse_args(argv[1:])
        except _ParseExit as exc:
            return exc.code
        if getattr(args, "offline", False) and args.preflight:
            sys.stderr.write("--preflight needs a connection; it cannot be combined with --offline\n")
            return 3
        return _VERB_FUNCS[verb](args, deps)
    except Exception as exc:  # no exception escapes main
        sys.stderr.write("error: {}\n".format(exc))
        return _exit_code(exc)


def _run_results(manifest_types, command, status, results, elapsed_seconds):
    return {
        "metadata": manifest_types.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": list(results),
    }


def run_results(command, status, results, elapsed_seconds):
    return _run_results(_load("manifest-types", "manifest_types", None),
                        command, status, results, elapsed_seconds)


def _write_run_results(deps, target_dir, command, status, results, start):
    data = _run_results(deps("manifest_types"), command, status, results,
                        round(time.monotonic() - start, 3))
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
        fh.write("\n")


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _context(args, deps):
    return deps("compile_task").build_context(args, repo_root=deps.repo_root)


def _compile(deps, ctx):
    ct = deps("compile_task")
    outcome = ct.compile_context(ctx, repo_root=deps.repo_root)
    if not _get(outcome, "ok"):
        ct.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
        return None
    return _get(outcome, "manifest")


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _load_state(deps, args):
    if getattr(args, "state", None):
        return deps("state_compare").load_state(args.state, repo_root=deps.repo_root)
    return None


def _selection(deps, args, manifest, state):
    if not (args.select or args.exclude):
        return None
    return deps("selector_engine").select(manifest, args.select, args.exclude,
                                          previous=state, repo_root=deps.repo_root)


def _connect(deps, ctx):
    return deps("connectors").connect(_get(ctx, "target"), repo_root=deps.repo_root)


def _introspect(deps, conn, dialect, manifest, target):
    ci = deps("catalog_introspector")
    return ci.introspect(conn, dialect, ci.schemas_for(manifest, extra=[]),
                         database=_get(target, "database"), repo_root=deps.repo_root)


def _catalog_and_previous(deps, ctx, args, manifest, state, conn):
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    catalog = _introspect(deps, conn, dialect, manifest, target)
    if getattr(args, "state", None):
        previous = state
    else:
        previous = deps("deploy_executor").read_previous(
            conn, dialect, _audit_schema(ctx), _get(_get(ctx, "project"), "name"),
            _get(target, "target_name"), repo_root=deps.repo_root)
    return catalog, previous


def _print_plan_error(exc):
    for message in _get(exc, "messages") or [str(exc)]:
        sys.stderr.write("{}\n".format(message))
    return 1


def _column(node, name):
    for col in _get(node, "columns") or []:
        if (_get(col, "name") or "").lower() == (name or "").lower():
            return col
    return None


def _modes(deps, manifest, dialect, sel):
    dc = deps("dialect_core")
    caps = _get(dialect, "capabilities")
    modes = {}
    for uid, node in (_get(manifest, "nodes") or {}).items():
        if _get(node, "resource_type") != "entity":
            continue
        if sel is not None and uid not in sel:
            continue
        modes[uid] = _get(dc.resolve_enforcement(node, caps, strict=False), "modes")
    return modes


# ---------------------------------------------------------------------------
# Refusals (R-DTASK-015, R-DTASK-016)
# ---------------------------------------------------------------------------

def _refusals(deps, p, manifest, catalog, dialect, conn):
    mt = deps("manifest_types")
    aligned = deps("dialect_core").align_names(manifest, catalog, dialect)
    a_dialect = aligned[1]
    nodes = _get(manifest, "nodes") or {}
    cat_nodes = list((_get(catalog, "nodes") or {}).values())
    cat_by_key = {mt.relation_key(n).lower(): n for n in cat_nodes}
    desired_by_key = {mt.relation_key(n).lower(): n for n in nodes.values()}
    steps = _get(p, "steps") or []
    renamed = {_get(s, "unique_id") for s in steps if _get(s, "kind") == "rename_table"}

    def catalog_key(step):
        uid = _get(step, "unique_id")
        node = nodes.get(uid)
        if node is None:
            return (_get(step, "relation_key") or "").lower()
        if uid in renamed and _get(node, "renamed_from"):
            old = dataclasses.replace(node, name=_get(node, "renamed_from"))
            return mt.relation_key(old).lower()
        return mt.relation_key(node).lower()

    def desired(step):
        node = nodes.get(_get(step, "unique_id"))
        if node is None:
            return _get(step, "relation_key"), None, None
        return mt.relation_key(node), _get(node, "original_file_path"), node

    # E501: required columns added to tables that have rows.
    e501 = []
    seen = set()
    has_rows = {}
    for step in steps:
        for reason in _get(step, "reasons") or []:
            if _get(reason, "kind") != "add_column":
                continue
            if not _get(_get(reason, "detail") or {}, "requires_empty_table"):
                continue
            rkey, path, node = desired(step)
            col_name = _get(reason, "column")
            col = _column(node, col_name)
            if col is not None and _get(col, "identity"):
                continue
            mark = (_get(step, "unique_id"), col_name)
            if mark in seen:
                continue
            seen.add(mark)
            ckey = catalog_key(step)
            if ckey not in has_rows:
                cnode = cat_by_key.get(ckey)
                has_rows[ckey] = cnode is not None and bool(conn.query(a_dialect.limit_query(
                    "SELECT 1 AS dmt_row FROM " + a_dialect.relation(cnode), 1)))
            if has_rows[ckey]:
                e501.append({
                    "code": "E501",
                    "relation_key": rkey,
                    "column": col_name,
                    "path": path,
                    "message": ("Cannot add {}.{}: the table has rows, and the column is not "
                                "nullable and has no default. Give it a default, or add it as "
                                "nullable, fill it, and then set nullable: false.").format(rkey, col_name),
                })

    # E502: DuckDB changes blocked by foreign keys in the database.
    e502 = []
    if _get(_get(dialect, "capabilities"), "index_blocks_alter"):
        dropped = {(_get(s, "relation_key") or "").lower() for s in steps
                   if _get(s, "kind") == "drop_table"}
        seen2 = set()

        def fk_name(dnode, cat_fk, ref_keys):
            cols = [c.lower() for c in _get(cat_fk, "columns") or []]
            for fk in _get(dnode, "foreign_keys") or []:
                ref = nodes.get(_get(fk, "ref_unique_id"))
                if ([c.lower() for c in _get(fk, "columns") or []] == cols and ref is not None
                        and mt.relation_key(ref).lower() in ref_keys):
                    return _get(fk, "name")
            return _get(cat_fk, "name")

        for step in steps:
            is_rebuild = _get(step, "kind") == "rebuild_table"
            for reason in _get(step, "reasons") or []:
                kind = "rebuild_table" if is_rebuild else _get(reason, "kind")
                column = None if is_rebuild else _get(reason, "column")
                ckey = catalog_key(step)
                tnode = cat_by_key.get(ckey)
                if tnode is None:
                    continue
                rkey, path, dnode = desired(step)
                tuid = _get(tnode, "unique_id")
                col = _column(dnode, column)
                blocks = kind in _BLOCKING_KINDS or (
                    kind == "add_column" and col is not None and not _get(col, "nullable"))
                if blocks:
                    for rnode in cat_nodes:
                        if rnode is tnode:
                            continue
                        rcat_key = mt.relation_key(rnode).lower()
                        if rcat_key in dropped:
                            continue
                        for fk in _get(rnode, "foreign_keys") or []:
                            if _get(fk, "ref_unique_id") != tuid:
                                continue
                            mark = (ckey, rcat_key, _get(fk, "name"))
                            if mark in seen2:
                                continue
                            seen2.add(mark)
                            ref_desired = desired_by_key.get(rcat_key)
                            name = fk_name(ref_desired, fk, {ckey, (rkey or "").lower()})
                            ref_node = ref_desired if ref_desired is not None else rnode
                            ref_key = mt.relation_key(ref_node)
                            e502.append({
                                "code": "E502",
                                "relation_key": rkey,
                                "column": column,
                                "path": path,
                                "message": (
                                    "Cannot change {rk}: the foreign key {fk} of {ref} depends on it, "
                                    "and DuckDB can't alter or rebuild a table that a foreign key "
                                    "depends on. Set that key's enforcement to test (or remove it "
                                    "from the model), run dmt apply --select {ent} to rebuild {ref} "
                                    "without it, then plan again.").format(
                                        rk=rkey, fk=name, ref=ref_key, ent=_get(ref_node, "name")),
                            })
                if kind == "drop_column":
                    for fk in _get(tnode, "foreign_keys") or []:
                        ref_uid = _get(fk, "ref_unique_id")
                        if ref_uid == tuid:
                            continue
                        mark = (ckey, None, _get(fk, "name"))
                        if mark in seen2:
                            continue
                        seen2.add(mark)
                        ref_cat = (_get(catalog, "nodes") or {}).get(ref_uid)
                        ref_keys = {mt.relation_key(ref_cat).lower()} if ref_cat is not None else set()
                        name = fk_name(dnode, fk, ref_keys)
                        e502.append({
                            "code": "E502",
                            "relation_key": rkey,
                            "column": column,
                            "path": path,
                            "message": (
                                "Cannot drop {rk}.{col}: the table's foreign key {fk} depends on it, "
                                "and DuckDB can't drop a column of a table that holds a foreign key. "
                                "Set that key's enforcement to test (or remove it from the model) and "
                                "plan again: {rk} is then rebuilt without the key, and the column "
                                "dropped with it.").format(rk=rkey, col=column, fk=name),
                        })
    return e501 + e502


def _print_refusals(refusals):
    for r in refusals:
        path = _get(r, "path")
        prefix = "{}: ".format(path) if path is not None else ""
        sys.stderr.write("{}error {}: {}\n".format(prefix, _get(r, "code"), _get(r, "message")))


def _write_refusal_plan(deps, p, target_dir, refusals):
    os.makedirs(target_dir, exist_ok=True)
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    data = {
        "metadata": deps("manifest_types").new_metadata(),
        "project_name": _get(p, "project_name"),
        "target_name": _get(p, "target_name"),
        "adapter_type": _get(p, "adapter_type"),
        "refusals": [{
            "code": r["code"], "relation_key": r["relation_key"], "column": r["column"],
            "path": r["path"], "message": r["message"],
        } for r in refusals],
    }
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


# ---------------------------------------------------------------------------
# Preflight (R-DTASK-011, R-DTASK-012)
# ---------------------------------------------------------------------------

def _preflight(deps, p, manifest, catalog, dialect, conn, sample_size):
    mt = deps("manifest_types")
    it = deps("integrity_tests")
    nodes = _get(manifest, "nodes") or {}
    enforcement = _get(p, "enforcement") or {}
    cat_keys = {mt.relation_key(n).lower() for n in (_get(catalog, "nodes") or {}).values()}
    targets = set()
    for step in _get(p, "steps") or []:
        uid = _get(step, "unique_id")
        kind = _get(step, "kind")
        modes = enforcement.get(uid) or {}
        if kind == "add_constraint":
            for reason in _get(step, "reasons") or []:
                name = _get(reason, "constraint")
                if modes.get(name) == "native":
                    targets.add((uid, name))
        elif kind == "alter_column_nullable":
            for reason in _get(step, "reasons") or []:
                if _get(_get(reason, "detail") or {}, "nullable") is False:
                    targets.add((uid, _get(reason, "column")))
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name))
            for col in _get(nodes.get(uid), "columns") or []:
                if not _get(col, "nullable"):
                    targets.add((uid, _get(col, "name")))
    entities = sorted({uid for uid, _ in targets
                       if uid in nodes and mt.relation_key(nodes[uid]).lower() in cat_keys})
    tests = [t for t in it.build_tests(manifest, enforcement, dialect, select=entities,
                                       include_native=True, repo_root=deps.repo_root)
             if (_get(t, "unique_id"), _get(t, "constraint")) in targets]
    run = it.run_tests(tests, conn, dialect, sample_size=sample_size or 5)
    violated = 0
    for r in _get(run, "results") or []:
        rel = mt.relation_key(nodes[_get(r, "unique_id")])
        status = _get(r, "status")
        if status == "fail":
            violated += 1
            print("Preflight: {} existing rows violate {} on {}".format(
                _get(r, "failures"), _get(r, "constraint"), rel))
            for row in _get(r, "sample") or []:
                print("  {}".format(json.dumps(row, default=str)))
        elif status == "error":
            print("Preflight: could not check {} on {}: {}".format(
                _get(r, "constraint"), rel, _get(r, "message")))
    print("Preflight: {} constraint(s) checked, {} violated".format(len(tests), violated))
    return violated > 0


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _profiles_dir(args, project_dir):
    given = getattr(args, "profiles_dir", None)
    if given:
        return os.path.abspath(given)
    candidates = [os.environ.get("DMT_PROFILES_DIR"), project_dir,
                  os.path.join(os.path.expanduser("~"), ".dmt"),
                  os.path.join(os.path.expanduser("~"), ".dbt")]
    for cand in candidates:
        if cand and os.path.isfile(os.path.join(cand, "profiles.yml")):
            return os.path.abspath(cand)
    return ""


def _cmd_debug(args, deps):
    ctx = _context(args, deps)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    print("dmt version: {}".format(deps("manifest_types").dmt_version()))
    print("project: {}".format(_get(project, "name")))
    print("project directory: {}".format(_get(ctx, "project_dir")))
    print("profiles directory: {}".format(_profiles_dir(args, _get(ctx, "project_dir"))))
    print("profile: {}".format(_get(target, "profile_name")))
    print("target: {}".format(_get(target, "target_name")))
    print("  type: {}".format(_get(target, "type")))
    print("  schema: {}".format(_get(target, "schema")))
    print("  database: {}".format(_get(target, "database")))
    print("  credentials:")
    for key, value in (_get(target, "credentials") or {}).items():
        secret = any(part in str(key).lower() for part in _SECRET_PARTS)
        print("    {}: {}".format(key, "***" if secret else value))
    conn = None
    try:
        conn = _connect(deps, ctx)
        conn.query("SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1")
    except Exception as exc:
        print("Connection test: FAILED {}".format(exc))
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _cmd_plan(args, deps):
    ctx = _context(args, deps)
    manifest = _compile(deps, ctx)
    if manifest is None:
        return 1
    planner = deps("migration_planner")
    state = _load_state(deps, args)
    sel = _selection(deps, args, manifest, state)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    target_dir = _get(ctx, "target_dir")
    conn = None if args.offline else _connect(deps, ctx)
    try:
        if conn is None:
            mt = deps("manifest_types")
            catalog = mt.Manifest(metadata=mt.new_metadata(), project_name=None,
                                  target_name=_get(target, "target_name"),
                                  adapter_type=_get(target, "type"))
            previous = state
        else:
            catalog, previous = _catalog_and_previous(deps, ctx, args, manifest, state, conn)
        try:
            p = planner.plan(manifest, catalog, dialect, previous=previous, select=sel,
                             repo_root=deps.repo_root)
        except planner.PlanError as exc:
            return _print_plan_error(exc)
        if conn is not None:
            refusals = _refusals(deps, p, manifest, catalog, dialect, conn)
            if refusals:
                _print_refusals(refusals)
                _write_refusal_plan(deps, p, target_dir, refusals)
                return 2
        planner.write_plan(p, target_dir)
        sql = planner.render_sql(p)
        if sql:
            print(sql.rstrip("\n"))
        for warning in _get(p, "warnings") or []:
            print("Warning: {}".format(warning))
        steps = _get(p, "steps") or []
        if steps:
            summary = _get(p, "summary") or {}
            print("Plan: {} to add, {} safe, {} destructive".format(
                _get(summary, "additive", 0), _get(summary, "safe", 0), _get(summary, "destructive", 0)))
        else:
            print("No changes.")
        if args.preflight and _preflight(deps, p, manifest, catalog, dialect, conn, args.sample_size):
            return 1
        return 2 if (args.detailed_exitcode and steps) else 0
    finally:
        if conn is not None:
            conn.close()


def _group_status(group, status_by_index):
    statuses = [status_by_index.get(_get(s, "index")) for s in _get(group, "steps") or []]
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _escape_template(text):
    return re.sub(r"\{[{%#]", lambda m: "{{ '" + m.group(0) + "' }}", text)


def _default_hints(group):
    lines = []
    for step in _get(group, "steps") or []:
        for reason in _get(step, "reasons") or []:
            if _get(reason, "kind") != "alter_column_default":
                continue
            detail = _get(reason, "detail") or {}
            if _get(detail, "sql") is True and _get(detail, "from") is not None:
                line = "    write in the model: default: {sql: " + json.dumps(
                    _get(detail, "from"), ensure_ascii=False) + "}"
                lines.append(_escape_template(line))
    return lines


def _cmd_apply(args, deps):
    start = time.monotonic()
    ctx = _context(args, deps)
    manifest = _compile(deps, ctx)
    if manifest is None:
        return 1
    planner = deps("migration_planner")
    executor = deps("deploy_executor")
    state = _load_state(deps, args)
    sel = _selection(deps, args, manifest, state)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    target_dir = _get(ctx, "target_dir")

    def refused():
        _write_run_results(deps, target_dir, "apply", "refused", [], start)
        return 2

    saved = None
    if args.plan_file:
        with open(args.plan_file, encoding="utf-8") as fh:
            raw = json.load(fh)
        if raw.get("refusals"):
            _print_refusals(raw["refusals"])
            return refused()
        saved = planner.read_plan(args.plan_file)

    conn = _connect(deps, ctx)
    try:
        catalog, previous = _catalog_and_previous(deps, ctx, args, manifest, state, conn)
        try:
            fresh = planner.plan(manifest, catalog, dialect, previous=previous, select=sel,
                                 repo_root=deps.repo_root)
        except planner.PlanError as exc:
            return _print_plan_error(exc)
        refusals = _refusals(deps, fresh, manifest, catalog, dialect, conn)
        if refusals:
            _print_refusals(refusals)
            return refused()
        p = fresh
        if saved is not None:
            saved_sql = [_get(s, "sql") for s in _get(saved, "steps") or []]
            fresh_sql = [_get(s, "sql") for s in _get(fresh, "steps") or []]
            if saved_sql != fresh_sql:
                sys.stderr.write("plan is stale: re-run dmt plan\n")
                return refused()
            p = saved
        if args.preflight and _preflight(deps, p, manifest, catalog, dialect, conn, args.sample_size):
            sys.stderr.write("Apply refused: existing rows violate constraints the plan would enforce\n")
            return refused()
        try:
            result = executor.apply(
                p, conn, dialect, manifest=manifest, audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_get(project, "on_apply_start"), hooks_end=_get(project, "on_apply_end"),
                break_lock=args.break_lock, repo_root=deps.repo_root)
        except Exception as exc:
            if _is_named(exc, "PolicyRefused", "LockHeld"):
                sys.stderr.write("error: {}\n".format(exc))
                return refused()
            raise

        steps = _get(p, "steps") or []
        rsteps = _get(result, "steps") or []
        status_by_index = {_get(r, "index"): _get(r, "status") for r in rsteps}
        groups = planner.group_steps(steps)
        statuses = [_group_status(g, status_by_index) for g in groups]
        for group, status in zip(groups, statuses):
            print("{} {} {}".format(_get(group, "label"), status, _get(group, "description")))
        results = [{
            "index": _get(r, "index"), "kind": _get(r, "kind"), "unique_id": _get(r, "unique_id"),
            "status": _get(r, "status"), "message": _get(r, "message"),
            "duration_ms": _get(r, "duration_ms"), "sql": _get(r, "sql"),
        } for r in rsteps]
        apply_status = _get(result, "status")

        if apply_status == "error":
            failed = next((r for r in rsteps if _get(r, "status") == "error"), None)
            print("Apply failed at step {}: {}".format(_get(failed, "index"), _get(failed, "message")))
            _write_run_results(deps, target_dir, "apply", "error", results, start)
            return 1
        if apply_status == "partial":
            validate = [st for g, st in zip(groups, statuses)
                        if _get((_get(g, "steps") or [None])[0], "phase") == "validate"]
            failed_count = sum(1 for st in validate if st != "success")
            print("Apply partly complete: {} of {} constraint validation(s) failed; those constraints "
                  "are in place but existing rows were not checked".format(failed_count, len(validate)))
            _write_run_results(deps, target_dir, "apply", "partial", results, start)
            return 1

        print("Apply complete: {} change(s)".format(len(groups)))
        run_status = "success"
        code = 0
        if steps and not args.skip_convergence_check:
            catalog2 = _introspect(deps, conn, dialect, manifest, target)
            again = planner.plan(manifest, catalog2, dialect, previous=manifest, select=sel,
                                 repo_root=deps.repo_root)
            again_steps = _get(again, "steps") or []
            if again_steps:
                again_groups = planner.group_steps(again_steps)
                print("Apply did not converge: a fresh plan still has {} change(s):".format(
                    len(again_groups)))
                for group in again_groups:
                    print("  {} {}".format(_get(group, "label"), _get(group, "description")))
                    for line in _default_hints(group):
                        print(line)
                run_status = "not_converged"
                code = 1
            else:
                print("Converged: a fresh plan has no changes.")
        _write_run_results(deps, target_dir, "apply", run_status, results, start)
        return code
    finally:
        conn.close()


def _cmd_test(args, deps):
    start = time.monotonic()
    ctx = _context(args, deps)
    manifest = _compile(deps, ctx)
    if manifest is None:
        return 1
    sel = _selection(deps, args, manifest, None)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    target_dir = _get(ctx, "target_dir")

    if args.fixtures:
        cf = deps("constraint_fixtures")
        modes = _modes(deps, manifest, dialect, sel)
        try:
            fixtures = cf.load_fixtures(_get(ctx, "project_dir"),
                                        _get(_get(ctx, "project"), "fixture_paths"), manifest)
        except cf.FixtureError as exc:
            for message in _get(exc, "messages") or []:
                sys.stderr.write("{}\n".format(message))
            return 1
        if not fixtures:
            print("No fixtures found.")
            return 0
        conn = _connect(deps, ctx)
        try:
            run = cf.run_fixtures(fixtures, manifest, modes, conn, dialect, select=sel,
                                  repo_root=deps.repo_root)
        finally:
            conn.close()
        results = _get(run, "results") or []
        for r in results:
            status = _get(r, "status")
            if status == "pass":
                print("PASS {} ({})".format(_get(r, "name"), _get(r, "message")))
            elif status == "fail":
                print("FAIL {}: {}".format(_get(r, "name"), _get(r, "message")))
            else:
                print("ERROR {}: {}".format(_get(r, "name"), _get(r, "message")))
        summary = _get(run, "summary") or {}
        print("Fixtures: {} passed, {} failed, {} errored".format(
            _get(summary, "pass", 0), _get(summary, "fail", 0), _get(summary, "error", 0)))
        run_status = _get(run, "status")
        _write_run_results(deps, target_dir, "test", run_status, [_as_dict(r) for r in results], start)
        return 1 if run_status == "fail" else 0

    it = deps("integrity_tests")
    conn = _connect(deps, ctx)
    try:
        scoped = manifest
        if sel is not None:
            nodes = _get(manifest, "nodes") or {}
            scoped = dataclasses.replace(manifest, nodes={uid: nodes[uid] for uid in sel if uid in nodes})
        catalog = _introspect(deps, conn, dialect, scoped, target)
        aligned = deps("dialect_core").align_names(manifest, catalog, dialect)
        a_manifest, a_dialect = aligned[0], aligned[1]
        modes = _modes(deps, a_manifest, a_dialect, sel)
        tests = it.build_tests(a_manifest, modes, a_dialect, select=sel,
                               include_native=args.all_tests, repo_root=deps.repo_root)
        run = it.run_tests(tests, conn, a_dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for r in results:
        status = _get(r, "status")
        if status == "pass":
            print("PASS {}".format(_get(r, "name")))
        elif status == "fail":
            print("FAIL {} ({} violating rows)".format(_get(r, "name"), _get(r, "failures")))
        else:
            print("ERROR {}: {}".format(_get(r, "name"), _get(r, "message")))
    summary = _get(run, "summary") or {}
    print("Tests: {} passed, {} failed, {} errored".format(
        _get(summary, "pass", 0), _get(summary, "fail", 0), _get(summary, "error", 0)))
    run_status = _get(run, "status")
    _write_run_results(deps, target_dir, "test", run_status, [_as_dict(r) for r in results], start)
    return 1 if run_status == "fail" else 0


def _cmd_unlock(args, deps):
    ctx = _context(args, deps)
    conn = _connect(deps, ctx)
    try:
        count = deps("deploy_executor").release_lock(
            conn, _get(ctx, "dialect"), _audit_schema(ctx), _get(_get(ctx, "project"), "name"),
            _get(_get(ctx, "target"), "target_name"), repo_root=deps.repo_root)
    finally:
        conn.close()
    print("Released {} lock(s)".format(count))
    return 0


_VERB_FUNCS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}
