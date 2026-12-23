"""deploy-task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time


VERBS = ("debug", "plan", "apply", "test", "unlock")

_TOP_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"

_SLUGS = {
    "catalog_introspector": "catalog-introspector",
    "compile_task": "compile-task",
    "connectors": "connectors",
    "constraint_fixtures": "constraint-fixtures",
    "deploy_executor": "deploy-executor",
    "dialect_core": "dialect-core",
    "integrity_tests": "integrity-tests",
    "manifest_types": "manifest-types",
    "migration_planner": "migration-planner",
    "selector_engine": "selector-engine",
    "state_compare": "state-compare",
}

_SECRET_PARTS = ("password", "passphrase", "secret", "token", "keyfile_json", "private_key", "dsn")

_REF_CHANGE_KINDS = (
    "rebuild_table",
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
)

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


# --------------------------------------------------------------------------
# Dependency loading


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen":
        parent = os.path.dirname(path)
        if parent == path:
            return path
        path = parent
    return os.path.dirname(path)


def _dep(name, repo_root):
    slug = _SLUGS[name]
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    package = not os.path.isfile(path)
    if package:
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=[os.path.dirname(path)] if package else None
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


# --------------------------------------------------------------------------
# Argument parsing


class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: error: {message}\n")
        raise _ParserExit(3)

    def exit(self, status=0, message=None):
        raise _ParserExit(status)


def _positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _build_parser(verb, ct):
    p = _Parser(prog=f"dmt {verb}", allow_abbrev=False)
    ct.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", dest="select", nargs="+", action="extend",
                       default=None, metavar="S", help=_HELP["select"])
        p.add_argument("--exclude", dest="exclude", nargs="+", action="extend",
                       default=None, metavar="S", help=_HELP["exclude"])
    if verb in ("plan", "apply"):
        p.add_argument("--state", dest="state", metavar="DIR", default=None, help=_HELP["state"])
    if verb == "plan":
        p.add_argument("--offline", action="store_true", help=_HELP["offline"])
        p.add_argument("--detailed-exitcode", dest="detailed_exitcode", action="store_true",
                       help=_HELP["detailed_exitcode"])
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true", help=_HELP["preflight"])
    if verb == "apply":
        p.add_argument("--skip-convergence-check", dest="skip_convergence_check",
                       action="store_true", help=_HELP["skip_convergence_check"])
        p.add_argument("--allow-destructive", dest="allow_destructive", action="store_true",
                       help=_HELP["allow_destructive"])
        p.add_argument("--plan", dest="plan_file", metavar="FILE", default=None, help=_HELP["plan"])
        p.add_argument("--break-lock", dest="break_lock", action="store_true", help=_HELP["break_lock"])
    if verb == "test":
        p.add_argument("--all", dest="all", action="store_true", help=_HELP["all"])
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", dest="sample_size", type=_positive_int, default=None,
                       metavar="N", help=_HELP["sample_size"])
    if verb == "test":
        p.add_argument("--fixtures", action="store_true", help=_HELP["fixtures"])
    return p


def _exit_code(exc):
    names = {c.__name__ for c in type(exc).__mro__}
    if names & {"ConfigError", "SelectorError"}:
        return 3
    if "ConnectionFailed" in names:
        return 4
    if names & {"PolicyRefused", "LockHeld"}:
        return 2
    return 1


# --------------------------------------------------------------------------
# Library entry points


def main(argv, *, repo_root=None):
    try:
        return _main(list(argv), repo_root)
    except _ParserExit as exc:
        return exc.status
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return _exit_code(exc)


def _main(argv, repo_root):
    if not argv or argv[0] not in VERBS:
        sys.stderr.write(_TOP_USAGE)
        return 3
    verb = argv[0]
    ct = _dep("compile_task", repo_root)
    args = _build_parser(verb, ct).parse_args(argv[1:])
    if verb == "plan" and args.preflight and args.offline:
        print("--preflight needs a connection; it cannot be combined with --offline", file=sys.stderr)
        return 3
    return _HANDLERS[verb](args, repo_root)


def run_results(command, status, results, elapsed_seconds):
    return _build_run_results(command, status, results, elapsed_seconds, None)


def _build_run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _dep("manifest_types", repo_root)
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def _write_results(target_dir, command, status, results, start, repo_root):
    doc = _build_run_results(command, status, results, round(time.monotonic() - start, 3), repo_root)
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, default=str)
        f.write("\n")


# --------------------------------------------------------------------------
# Shared steps


def _compile(ct, ctx, repo_root):
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    if not _g(outcome, "ok"):
        ct.print_diagnostics(_g(outcome, "diagnostics") or [], sys.stderr)
        return None
    return _g(outcome, "manifest")


def _audit_schema(ctx):
    defaults = _g(_g(ctx, "project"), "defaults") or {}
    return _g(defaults, "audit_schema") or _g(_g(ctx, "target"), "schema")


def _selection(args, manifest, state, repo_root):
    if not (args.select or args.exclude):
        return None
    se = _dep("selector_engine", repo_root)
    return se.select(manifest, args.select, args.exclude, previous=state, repo_root=repo_root)


def _introspect(conn, ctx, manifest, repo_root):
    ci = _dep("catalog_introspector", repo_root)
    return ci.introspect(
        conn,
        _g(ctx, "dialect"),
        ci.schemas_for(manifest, extra=[]),
        database=_g(_g(ctx, "target"), "database"),
        repo_root=repo_root,
    )


def _previous(args, state, conn, ctx, repo_root):
    if args.state:
        return state
    if conn is None:
        return None
    de = _dep("deploy_executor", repo_root)
    return de.read_previous(
        conn,
        _g(ctx, "dialect"),
        _audit_schema(ctx),
        _g(_g(ctx, "project"), "name"),
        _g(_g(ctx, "target"), "target_name"),
        repo_root=repo_root,
    )


def _print_plan_error(exc):
    for message in _g(exc, "messages"):
        print(message, file=sys.stderr)


def _steps(plan):
    return list(_g(plan, "steps") or [])


# --------------------------------------------------------------------------
# Refusals (R-DTASK-015, R-DTASK-016)


def _catalog_index(mt, catalog):
    return {mt.relation_key(n).lower(): n for n in (_g(catalog, "nodes") or {}).values()}


def _catalog_node(mt, node, by_key):
    rk = mt.relation_key(node)
    found = by_key.get(rk.lower())
    renamed = _g(node, "renamed_from")
    if found is None and renamed:
        found = by_key.get((rk.rsplit(".", 1)[0] + "." + renamed).lower())
    return found


def _column(node, name):
    for col in _g(node, "columns") or []:
        if _g(col, "name") == name:
            return col
    return None


def _refusal(code, relation_key, column, path, message):
    return {"code": code, "relation_key": relation_key, "column": column, "path": path, "message": message}


def _empty_table_refusals(mt, plan, manifest, catalog, dialect, conn):
    nodes = _g(manifest, "nodes") or {}
    by_key = _catalog_index(mt, catalog)
    has_rows = {}
    seen = set()
    out = []
    for step in _steps(plan):
        uid = _g(step, "unique_id")
        for reason in _g(step, "reasons") or []:
            if _g(reason, "kind") != "add_column" or not _g(_g(reason, "detail") or {}, "requires_empty_table"):
                continue
            column = _g(reason, "column")
            node = nodes.get(uid)
            if _g(_column(node, column), "identity") or (uid, column) in seen:
                continue
            seen.add((uid, column))
            cat = _catalog_node(mt, node, by_key)
            key = mt.relation_key(cat).lower()
            if key not in has_rows:
                sql = dialect.limit_query(f"SELECT 1 AS dmt_row FROM {dialect.relation(cat)}", 1)
                has_rows[key] = bool(conn.query(sql))
            if has_rows[key]:
                rk = mt.relation_key(node)
                out.append(_refusal(
                    "E501", rk, column, _g(node, "original_file_path"),
                    f"Cannot add {rk}.{column}: the table has rows, and the column is not nullable "
                    f"and has no default. Give it a default, or add it as nullable, fill it, and then "
                    f"set nullable: false.",
                ))
    return out


def _fk_name(fk, referencing, desired_of):
    desired = desired_of.get(_g(referencing, "unique_id"))
    ref_desired = desired_of.get(_g(fk, "ref_unique_id"))
    cols = [str(c).lower() for c in _g(fk, "columns") or []]
    for dfk in _g(desired, "foreign_keys") or []:
        if [str(c).lower() for c in _g(dfk, "columns") or []] == cols and \
                _g(dfk, "ref_unique_id") == _g(ref_desired, "unique_id"):
            return _g(dfk, "name")
    return _g(fk, "name")


def _fk_refusals(mt, plan, manifest, catalog, dialect):
    if not _g(_g(dialect, "capabilities"), "index_blocks_alter"):
        return []
    nodes = _g(manifest, "nodes") or {}
    cat_nodes = _g(catalog, "nodes") or {}
    by_key = _catalog_index(mt, catalog)
    desired_of = {}
    for node in nodes.values():
        cat = _catalog_node(mt, node, by_key)
        if cat is not None:
            desired_of[_g(cat, "unique_id")] = node
    steps = _steps(plan)
    dropped = {str(_g(s, "relation_key")).lower() for s in steps if _g(s, "kind") == "drop_table"}
    referencing = {}
    for table in cat_nodes.values():
        for fk in _g(table, "foreign_keys") or []:
            referencing.setdefault(_g(fk, "ref_unique_id"), []).append((table, fk))
    seen = set()
    out = []
    for step in steps:
        if _g(step, "kind") == "rebuild_table":
            changes = [("rebuild_table", None)]
        else:
            changes = [(_g(r, "kind"), _g(r, "column")) for r in _g(step, "reasons") or []]
        uid = _g(step, "unique_id")
        desired = nodes.get(uid)
        for kind, column in changes:
            not_null_add = kind == "add_column" and _g(_column(desired, column), "nullable") is False
            if kind not in _REF_CHANGE_KINDS and not not_null_add:
                continue
            if desired is not None:
                cat = _catalog_node(mt, desired, by_key)
            else:
                cat = by_key.get(str(_g(step, "relation_key")).lower())
            if cat is None:
                continue
            cat_uid = _g(cat, "unique_id")
            rk = mt.relation_key(desired) if desired is not None else mt.relation_key(cat)
            path = _g(desired, "original_file_path")
            for table, fk in referencing.get(cat_uid, []):
                rrk = mt.relation_key(table)
                if _g(table, "unique_id") == cat_uid or rrk.lower() in dropped:
                    continue
                key = ("ref", cat_uid, _g(table, "unique_id"), _g(fk, "name"))
                if key in seen:
                    continue
                seen.add(key)
                name = _fk_name(fk, table, desired_of)
                out.append(_refusal(
                    "E502", rk, column, path,
                    f"Cannot change {rk}: the foreign key {name} of {rrk} depends on it, and DuckDB "
                    f"can't alter or rebuild a table that a foreign key depends on, or drop the key. "
                    f"Set the key's enforcement to test in the model, recreate {rrk} without it "
                    f"(CREATE TABLE ... AS SELECT * FROM {rrk}, drop the table and rename the copy; "
                    f"the next apply restores its other keys), and plan again.",
                ))
            if kind == "drop_column":
                for fk in _g(cat, "foreign_keys") or []:
                    key = ("own", cat_uid, _g(fk, "name"))
                    if key in seen:
                        continue
                    seen.add(key)
                    name = _fk_name(fk, cat, desired_of)
                    out.append(_refusal(
                        "E502", rk, column, path,
                        f"Cannot drop {rk}.{column}: the table's foreign key {name} depends on it, and "
                        f"DuckDB can't drop a column of a table that holds a foreign key, or drop the key. "
                        f"Set the key's enforcement to test in the model, recreate {rk} without it "
                        f"(CREATE TABLE ... AS SELECT * FROM {rk}, drop the table and rename the copy; "
                        f"the next apply restores its other keys), and plan again.",
                    ))
    return out


def _refusals(plan, manifest, catalog, dialect, conn, repo_root):
    mt = _dep("manifest_types", repo_root)
    return (_empty_table_refusals(mt, plan, manifest, catalog, dialect, conn)
            + _fk_refusals(mt, plan, manifest, catalog, dialect))


def _print_refusals(refusals):
    for r in refusals:
        path = r.get("path")
        prefix = f"{path}: " if path else ""
        print(f"{prefix}error {r['code']}: {r['message']}", file=sys.stderr)


def _write_refused_plan(plan, refusals, target_dir, repo_root):
    mt = _dep("manifest_types", repo_root)
    os.makedirs(target_dir, exist_ok=True)
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    doc = {
        "metadata": mt.new_metadata(),
        "project_name": _g(plan, "project_name"),
        "target_name": _g(plan, "target_name"),
        "adapter_type": _g(plan, "adapter_type"),
        "refusals": refusals,
    }
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")


# --------------------------------------------------------------------------
# Preflight (R-DTASK-011, R-DTASK-012)


def _preflight(plan, manifest, catalog, dialect, conn, sample_size, repo_root):
    mt = _dep("manifest_types", repo_root)
    it = _dep("integrity_tests", repo_root)
    nodes = _g(manifest, "nodes") or {}
    enforcement = _g(plan, "enforcement") or {}
    targets = set()
    for step in _steps(plan):
        kind = _g(step, "kind")
        uid = _g(step, "unique_id")
        modes = enforcement.get(uid) or {}
        reasons = _g(step, "reasons") or []
        if kind == "add_constraint":
            for reason in reasons:
                name = _g(reason, "constraint")
                if modes.get(name) == "native":
                    targets.add((uid, name))
        elif kind == "alter_column_nullable":
            for reason in reasons:
                if _g(_g(reason, "detail") or {}, "nullable") is False:
                    targets.add((uid, _g(reason, "column")))
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name))
            for col in _g(nodes[uid], "columns") or []:
                if not _g(col, "nullable"):
                    targets.add((uid, _g(col, "name")))
    tables = set(_catalog_index(mt, catalog))
    entities = {uid for uid, _ in targets if mt.relation_key(nodes[uid]).lower() in tables}
    targets = {t for t in targets if t[0] in entities}
    tests = it.build_tests(manifest, enforcement, dialect, select=sorted(entities),
                           include_native=True, repo_root=repo_root)
    tests = [t for t in tests if (_g(t, "unique_id"), _g(t, "constraint")) in targets]
    run = it.run_tests(tests, conn, dialect, sample_size=sample_size)
    violated = 0
    for result in _g(run, "results") or []:
        status = _g(result, "status")
        constraint = _g(result, "constraint")
        rk = mt.relation_key(nodes[_g(result, "unique_id")])
        if status == "fail":
            violated += 1
            print(f"Preflight: {_g(result, 'failures')} existing rows violate {constraint} on {rk}")
            for row in _g(result, "sample") or []:
                print(f"  {json.dumps(row, default=str)}")
        elif status == "error":
            print(f"Preflight: could not check {constraint} on {rk}: {_g(result, 'message')}")
    print(f"Preflight: {len(tests)} constraint(s) checked, {violated} violated")
    return violated > 0


# --------------------------------------------------------------------------
# Verbs


def _profiles_dir(args, project_dir):
    if args.profiles_dir:
        return os.path.abspath(args.profiles_dir)
    env = os.environ.get("DMT_PROFILES_DIR")
    if env:
        return os.path.abspath(env)
    for d in (project_dir, os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")):
        if os.path.isfile(os.path.join(d, "profiles.yml")):
            return d
    return project_dir


def _is_secret(key):
    lowered = str(key).lower()
    return any(part in lowered for part in _SECRET_PARTS)


def _debug(args, repo_root):
    ct = _dep("compile_task", repo_root)
    mt = _dep("manifest_types", repo_root)
    cn = _dep("connectors", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    project = _g(ctx, "project")
    target = _g(ctx, "target")
    project_dir = _g(ctx, "project_dir")
    print(f"dmt version: {mt.dmt_version()}")
    print(f"project: {_g(project, 'name')}")
    print(f"project directory: {project_dir}")
    print(f"profiles directory: {_profiles_dir(args, project_dir)}")
    print(f"profile: {_g(target, 'profile_name')}")
    print(f"target: {_g(target, 'target_name')}")
    print(f"  type: {_g(target, 'type')}")
    print(f"  schema: {_g(target, 'schema')}")
    print(f"  database: {_g(target, 'database')}")
    print("  credentials:")
    for key, value in (_g(target, "credentials") or {}).items():
        print(f"    {key}: {'***' if _is_secret(key) else value}")
    sql = "SELECT 1 FROM DUAL" if _g(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = cn.connect(target, repo_root=repo_root)
        conn.query(sql)
    except Exception as exc:
        print(f"Connection test: FAILED {exc}")
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _plan(args, repo_root):
    ct = _dep("compile_task", repo_root)
    mt = _dep("manifest_types", repo_root)
    mp = _dep("migration_planner", repo_root)
    sc = _dep("state_compare", repo_root)
    cn = _dep("connectors", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    manifest = _compile(ct, ctx, repo_root)
    if manifest is None:
        return 1
    dialect = _g(ctx, "dialect")
    target_dir = _g(ctx, "target_dir")
    state = sc.load_state(args.state, repo_root=repo_root) if args.state else None
    select = _selection(args, manifest, state, repo_root)
    conn = None if args.offline else cn.connect(_g(ctx, "target"), repo_root=repo_root)
    try:
        catalog = mt.Manifest() if conn is None else _introspect(conn, ctx, manifest, repo_root)
        previous = _previous(args, state, conn, ctx, repo_root)
        try:
            plan = mp.plan(manifest, catalog, dialect, previous=previous, select=select, repo_root=repo_root)
        except mp.PlanError as exc:
            _print_plan_error(exc)
            return 1
        refusals = _refusals(plan, manifest, catalog, dialect, conn, repo_root) if conn is not None else []
        if refusals:
            _print_refusals(refusals)
            _write_refused_plan(plan, refusals, target_dir, repo_root)
            return 2
        mp.write_plan(plan, target_dir)
        sql = mp.render_sql(plan)
        if sql:
            print(sql.rstrip("\n"))
        for warning in _g(plan, "warnings") or []:
            print(f"Warning: {warning}")
        steps = _steps(plan)
        if steps:
            summary = _g(plan, "summary") or {}
            print(f"Plan: {summary.get('additive', 0)} to add, {summary.get('safe', 0)} safe, "
                  f"{summary.get('destructive', 0)} destructive")
        else:
            print("No changes.")
        if args.preflight and _preflight(plan, manifest, catalog, dialect, conn,
                                         args.sample_size or 5, repo_root):
            return 1
        if args.detailed_exitcode and steps:
            return 2
        return 0
    finally:
        if conn is not None:
            conn.close()


def _group_status(statuses):
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _step_result(step):
    return {
        "index": _g(step, "index"),
        "kind": _g(step, "kind"),
        "unique_id": _g(step, "unique_id"),
        "status": _g(step, "status"),
        "message": _g(step, "message"),
        "duration_ms": _g(step, "duration_ms"),
        "sql": _g(step, "sql"),
    }


def _apply(args, repo_root):
    start = time.monotonic()
    ct = _dep("compile_task", repo_root)
    mp = _dep("migration_planner", repo_root)
    de = _dep("deploy_executor", repo_root)
    sc = _dep("state_compare", repo_root)
    cn = _dep("connectors", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    manifest = _compile(ct, ctx, repo_root)
    if manifest is None:
        return 1
    project = _g(ctx, "project")
    dialect = _g(ctx, "dialect")
    target_dir = _g(ctx, "target_dir")
    if args.plan_file:
        with open(args.plan_file, encoding="utf-8") as f:
            saved_doc = json.load(f)
        if "refusals" in saved_doc:
            _print_refusals(saved_doc["refusals"])
            _write_results(target_dir, "apply", "refused", [], start, repo_root)
            return 2
    state = sc.load_state(args.state, repo_root=repo_root) if args.state else None
    select = _selection(args, manifest, state, repo_root)
    conn = cn.connect(_g(ctx, "target"), repo_root=repo_root)
    try:
        catalog = _introspect(conn, ctx, manifest, repo_root)
        previous = _previous(args, state, conn, ctx, repo_root)
        try:
            fresh = mp.plan(manifest, catalog, dialect, previous=previous, select=select, repo_root=repo_root)
        except mp.PlanError as exc:
            _print_plan_error(exc)
            return 1
        refusals = _refusals(fresh, manifest, catalog, dialect, conn, repo_root)
        if refusals:
            _print_refusals(refusals)
            _write_results(target_dir, "apply", "refused", [], start, repo_root)
            return 2
        plan = fresh
        if args.plan_file:
            plan = mp.read_plan(args.plan_file)
            if [_g(s, "sql") for s in _steps(plan)] != [_g(s, "sql") for s in _steps(fresh)]:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                _write_results(target_dir, "apply", "refused", [], start, repo_root)
                return 2
        if args.preflight and _preflight(plan, manifest, catalog, dialect, conn,
                                         args.sample_size or 5, repo_root):
            print("Apply refused: existing rows violate constraints the plan would enforce", file=sys.stderr)
            _write_results(target_dir, "apply", "refused", [], start, repo_root)
            return 2
        try:
            result = de.apply(
                plan, conn, dialect,
                manifest=manifest,
                audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_g(project, "on_apply_start"),
                hooks_end=_g(project, "on_apply_end"),
                break_lock=args.break_lock,
                repo_root=repo_root,
            )
        except Exception as exc:
            if _exit_code(exc) != 2:
                raise
            print(f"error: {exc}", file=sys.stderr)
            _write_results(target_dir, "apply", "refused", [], start, repo_root)
            return 2
        step_results = list(_g(result, "steps") or [])
        by_index = {_g(s, "index"): _g(s, "status") for s in step_results}
        steps = _steps(plan)
        groups = mp.group_steps(steps)
        group_statuses = []
        for group in groups:
            status = _group_status([by_index.get(_g(s, "index")) for s in _g(group, "steps")])
            group_statuses.append(status)
            print(f"{_g(group, 'label')} {status} {_g(group, 'description')}")
        status = _g(result, "status")
        results = [_step_result(s) for s in step_results]
        if status == "success":
            print(f"Apply complete: {len(groups)} change(s)")
            code = 0
        elif status == "partial":
            validate = [st for group, st in zip(groups, group_statuses)
                        if _g(_g(group, "steps")[0], "phase") == "validate"]
            failed = sum(1 for st in validate if st != "success")
            print(f"Apply partly complete: {failed} of {len(validate)} constraint validation(s) failed; "
                  f"those constraints are in place but existing rows were not checked")
            code = 1
        else:
            failed_step = next(s for s in step_results if _g(s, "status") == "error")
            print(f"Apply failed at step {_g(failed_step, 'index')}: {_g(failed_step, 'message')}")
            code = 1
        if status == "success" and steps and not args.skip_convergence_check:
            again_catalog = _introspect(conn, ctx, manifest, repo_root)
            again = mp.plan(manifest, again_catalog, dialect, previous=manifest, select=select,
                            repo_root=repo_root)
            again_steps = _steps(again)
            if again_steps:
                again_groups = mp.group_steps(again_steps)
                print(f"Apply did not converge: a fresh plan still has {len(again_groups)} change(s):")
                for group in again_groups:
                    print(f"  {_g(group, 'label')} {_g(group, 'description')}")
                status = "not_converged"
                code = 1
            else:
                print("Converged: a fresh plan has no changes.")
        _write_results(target_dir, "apply", status, results, start, repo_root)
        return code
    finally:
        conn.close()


def _test(args, repo_root):
    start = time.monotonic()
    ct = _dep("compile_task", repo_root)
    dc = _dep("dialect_core", repo_root)
    it = _dep("integrity_tests", repo_root)
    cn = _dep("connectors", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    manifest = _compile(ct, ctx, repo_root)
    if manifest is None:
        return 1
    dialect = _g(ctx, "dialect")
    target_dir = _g(ctx, "target_dir")
    select = _selection(args, manifest, None, repo_root)
    capabilities = _g(dialect, "capabilities")
    modes = {}
    for uid, node in (_g(manifest, "nodes") or {}).items():
        if _g(node, "resource_type") == "entity" and (select is None or uid in select):
            modes[uid] = _g(dc.resolve_enforcement(node, capabilities, strict=False), "modes")
    if args.fixtures:
        return _test_fixtures(ctx, manifest, modes, select, start, repo_root)
    conn = cn.connect(_g(ctx, "target"), repo_root=repo_root)
    try:
        tests = it.build_tests(manifest, modes, dialect, select=select, include_native=args.all,
                               repo_root=repo_root)
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = list(_g(run, "results") or [])
    for result in results:
        status = _g(result, "status")
        name = _g(result, "name")
        if status == "pass":
            print(f"PASS {name}")
        elif status == "fail":
            print(f"FAIL {name} ({_g(result, 'failures')} violating rows)")
        else:
            print(f"ERROR {name}: {_g(result, 'message')}")
    summary = _g(run, "summary") or {}
    print(f"Tests: {summary.get('pass', 0)} passed, {summary.get('fail', 0)} failed, "
          f"{summary.get('error', 0)} errored")
    run_status = _g(run, "status")
    _write_results(target_dir, "test", run_status, [_as_dict(r) for r in results], start, repo_root)
    return 1 if run_status == "fail" else 0


def _test_fixtures(ctx, manifest, modes, select, start, repo_root):
    cf = _dep("constraint_fixtures", repo_root)
    cn = _dep("connectors", repo_root)
    project = _g(ctx, "project")
    try:
        fixtures = cf.load_fixtures(_g(ctx, "project_dir"), _g(project, "fixture_paths"), manifest)
    except cf.FixtureError as exc:
        for message in _g(exc, "messages"):
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = cn.connect(_g(ctx, "target"), repo_root=repo_root)
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, _g(ctx, "dialect"), select=select,
                              repo_root=repo_root)
    finally:
        conn.close()
    results = list(_g(run, "results") or [])
    for result in results:
        status = _g(result, "status")
        name = _g(result, "name")
        message = _g(result, "message")
        if status == "pass":
            print(f"PASS {name} ({message})")
        elif status == "fail":
            print(f"FAIL {name}: {message}")
        else:
            print(f"ERROR {name}: {message}")
    summary = _g(run, "summary") or {}
    print(f"Fixtures: {summary.get('pass', 0)} passed, {summary.get('fail', 0)} failed, "
          f"{summary.get('error', 0)} errored")
    run_status = _g(run, "status")
    _write_results(_g(ctx, "target_dir"), "test", run_status, [_as_dict(r) for r in results],
                   start, repo_root)
    return 1 if run_status == "fail" else 0


def _unlock(args, repo_root):
    ct = _dep("compile_task", repo_root)
    de = _dep("deploy_executor", repo_root)
    cn = _dep("connectors", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    target = _g(ctx, "target")
    conn = cn.connect(target, repo_root=repo_root)
    try:
        released = de.release_lock(
            conn,
            _g(ctx, "dialect"),
            _audit_schema(ctx),
            _g(_g(ctx, "project"), "name"),
            _g(target, "target_name"),
            repo_root=repo_root,
        )
    finally:
        conn.close()
    print(f"Released {released} lock(s)")
    return 0


_HANDLERS = {
    "debug": _debug,
    "plan": _plan,
    "apply": _apply,
    "test": _test,
    "unlock": _unlock,
}
