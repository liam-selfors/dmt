"""Deploy task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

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


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _dep(name, repo_root):
    slug = _SLUGS[name]
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _names(exc):
    return {c.__name__ for c in type(exc).__mro__}


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

_VERB_NAMES = ("debug", "plan", "apply", "test", "unlock")
_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"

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


class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(3, "%s: error: %s\n" % (self.prog, message))


def _positive_int(text):
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _build_parser(verb, ct):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", dest="select", nargs="+", action="extend",
                       default=None, metavar="S", help=_HELP["select"])
        p.add_argument("--exclude", dest="exclude", nargs="+", action="extend",
                       default=None, metavar="S", help=_HELP["exclude"])
    if verb in ("plan", "apply"):
        p.add_argument("--state", dest="state", default=None, metavar="DIR",
                       help=_HELP["state"])
    if verb == "plan":
        p.add_argument("--offline", action="store_true", help=_HELP["offline"])
        p.add_argument("--detailed-exitcode", dest="detailed_exitcode",
                       action="store_true", help=_HELP["detailed_exitcode"])
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true", help=_HELP["preflight"])
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", dest="sample_size", type=_positive_int,
                       default=None, metavar="N", help=_HELP["sample_size"])
    if verb == "apply":
        p.add_argument("--allow-destructive", dest="allow_destructive",
                       action="store_true", help=_HELP["allow_destructive"])
        p.add_argument("--plan", dest="plan", default=None, metavar="FILE",
                       help=_HELP["plan"])
        p.add_argument("--break-lock", dest="break_lock", action="store_true",
                       help=_HELP["break_lock"])
        p.add_argument("--skip-convergence-check", dest="skip_convergence_check",
                       action="store_true", help=_HELP["skip_convergence_check"])
    if verb == "test":
        p.add_argument("--all", dest="all", action="store_true", help=_HELP["all"])
        p.add_argument("--fixtures", dest="fixtures", action="store_true",
                       help=_HELP["fixtures"])
    return p


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _setup(args, repo_root):
    ct = _dep("compile_task", repo_root)
    ctx = ct.build_context(args, repo_root=repo_root)
    return ct, ctx


def _compile(ct, ctx, repo_root):
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    ct.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    if not _get(outcome, "ok"):
        return None
    return _get(outcome, "manifest")


def _selection(args, manifest, repo_root):
    if not (args.select or args.exclude):
        return None
    state = getattr(args, "state", None)
    previous = None
    if state:
        previous = _dep("state_compare", repo_root).load_state(state, repo_root=repo_root)
    return _dep("selector_engine", repo_root).select(
        manifest, args.select, args.exclude, previous=previous, repo_root=repo_root)


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults")
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _catalog(conn, ctx, manifest, repo_root):
    ci = _dep("catalog_introspector", repo_root)
    return ci.introspect(conn, _get(ctx, "dialect"), ci.schemas_for(manifest, extra=[]),
                         database=_get(_get(ctx, "target"), "database"),
                         repo_root=repo_root)


def _previous(args, conn, ctx, repo_root):
    if args.state:
        return _dep("state_compare", repo_root).load_state(args.state, repo_root=repo_root)
    if conn is None:
        return None
    return _dep("deploy_executor", repo_root).read_previous(
        conn, _get(ctx, "dialect"), _audit_schema(ctx),
        _get(_get(ctx, "project"), "name"), _get(_get(ctx, "target"), "target_name"),
        repo_root=repo_root)


def _print_messages(exc):
    for message in _get(exc, "messages"):
        print(message, file=sys.stderr)


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
        f.write("\n")


def _run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _dep("manifest_types", repo_root)
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def run_results(command, status, results, elapsed_seconds):
    return _run_results(command, status, results, elapsed_seconds, None)


def _write_run_results(target_dir, data):
    _write_json(os.path.join(target_dir, "run_results.json"), data)


def _elapsed(start):
    return round(time.monotonic() - start, 3)


# ---------------------------------------------------------------------------
# Refusals (E501, E502)
# ---------------------------------------------------------------------------

_FK_BLOCKED = {"rebuild_table", "rename_table", "rename_column", "drop_column",
               "alter_column_type", "alter_column_nullable"}


def _refusal(code, relation_key, column, path, message):
    return {"code": code, "relation_key": relation_key, "column": column,
            "path": path, "message": message}


def _refusal_line(r):
    path = _get(r, "path")
    if path:
        return "%s: error %s: %s" % (path, _get(r, "code"), _get(r, "message"))
    return "error %s: %s" % (_get(r, "code"), _get(r, "message"))


def _find_column(node, name):
    lowered = str(name).lower()
    return next((c for c in _get(node, "columns", []) if str(_get(c, "name")).lower() == lowered),
                None)


def _refusals(p, manifest, catalog, conn, dialect, repo_root):
    mt = _dep("manifest_types", repo_root)
    nodes = _get(manifest, "nodes")
    steps = _get(p, "steps")
    renamed = {_get(step, "unique_id") for step in steps
               for r in _get(step, "reasons") if _get(r, "kind") == "rename_table"}

    def catalog_named(uid):
        node = nodes[uid]
        if uid in renamed:
            node = dataclasses.replace(node, name=_get(node, "renamed_from"))
        return node

    refusals = []

    # E501: a required column added to a table that has rows.
    seen = set()
    has_rows = {}
    for step in steps:
        uid = _get(step, "unique_id")
        for r in _get(step, "reasons"):
            if _get(r, "kind") != "add_column" or not _get(_get(r, "detail"), "requires_empty_table"):
                continue
            column = _get(r, "column")
            node = nodes[uid]
            if _get(_find_column(node, column), "identity") or (uid, column) in seen:
                continue
            seen.add((uid, column))
            rel = dialect.relation(catalog_named(uid))
            if rel not in has_rows:
                rows = conn.query(dialect.limit_query("SELECT 1 AS dmt_row FROM %s" % rel, 1))
                has_rows[rel] = bool(rows)
            if has_rows[rel]:
                rk = mt.relation_key(node)
                refusals.append(_refusal(
                    "E501", rk, column, _get(node, "original_file_path"),
                    "Cannot add %s.%s: the table has rows, and the column is not nullable "
                    "and has no default. Give it a default, or add it as nullable, fill it, "
                    "and then set nullable: false." % (rk, column)))

    # E502: DuckDB changes that a native foreign key blocks.
    if _get(_get(dialect, "capabilities"), "index_blocks_alter"):
        refusals.extend(_fk_refusals(steps, nodes, catalog, catalog_named, mt))
    return refusals


def _fk_refusals(steps, nodes, catalog, catalog_named, mt):
    def key(n):
        return mt.relation_key(n).lower()

    cat_nodes = list(_get(catalog, "nodes").values())
    cat_by_key = {key(n): n for n in cat_nodes}
    desired_by_cat_key = {key(catalog_named(uid)): node for uid, node in nodes.items()}
    dropped = {str(_get(s, "relation_key")).lower() for s in steps
               if _get(s, "kind") == "drop_table"}

    def fk_name(desired, cat_fk):
        cols = [str(c).lower() for c in _get(cat_fk, "columns")]
        ref = str(_get(cat_fk, "ref_unique_id")).lower()
        for dfk in _get(desired, "foreign_keys", []):
            dcols = [str(c).lower() for c in _get(dfk, "columns")]
            if dcols == cols and "table." + key(catalog_named(_get(dfk, "ref_unique_id"))) == ref:
                return _get(dfk, "name")
        return _get(cat_fk, "name")

    out = []
    seen = set()
    for step in steps:
        uid = _get(step, "unique_id")
        if _get(step, "kind") == "rebuild_table":
            changes = [("rebuild_table", None)]
        else:
            changes = [(_get(r, "kind"), _get(r, "column")) for r in _get(step, "reasons")]
        for kind, column in changes:
            desired = nodes.get(uid)
            if not (kind in _FK_BLOCKED or
                    (kind == "add_column" and not _get(_find_column(desired, column), "nullable"))):
                continue
            if desired is not None:
                table = cat_by_key.get(key(catalog_named(uid)))
                rk_fn = lambda: mt.relation_key(desired)
            else:
                table = cat_by_key.get(str(_get(step, "relation_key")).lower())
                rk_fn = lambda: mt.relation_key(table)
            if table is None:
                continue
            rk = rk_fn()
            path = _get(desired, "original_file_path")
            table_key = key(table)
            table_uid = str(_get(table, "unique_id")).lower()
            for other in cat_nodes:
                other_key = key(other)
                if other_key == table_key or other_key in dropped:
                    continue
                for fk in _get(other, "foreign_keys"):
                    if str(_get(fk, "ref_unique_id")).lower() != table_uid:
                        continue
                    dedup = ("ref", table_key, other_key, _get(fk, "name"))
                    if dedup in seen:
                        continue
                    seen.add(dedup)
                    name = fk_name(desired_by_cat_key.get(other_key), fk)
                    ref_rk = mt.relation_key(other)
                    out.append(_refusal(
                        "E502", rk, column, path,
                        "Cannot change %s: the foreign key %s of %s depends on it, and DuckDB "
                        "can't alter or rebuild a table that a foreign key depends on, or drop "
                        "the key. Set the key's enforcement to test in the model, recreate %s "
                        "without it (CREATE TABLE ... AS SELECT * FROM %s, drop the table and "
                        "rename the copy; the next apply restores its other keys), and plan "
                        "again." % (rk, name, ref_rk, ref_rk, ref_rk)))
            if kind == "drop_column":
                for fk in _get(table, "foreign_keys"):
                    dedup = ("own", table_key, _get(fk, "name"))
                    if dedup in seen:
                        continue
                    seen.add(dedup)
                    name = fk_name(desired_by_cat_key.get(table_key), fk)
                    out.append(_refusal(
                        "E502", rk, column, path,
                        "Cannot drop %s.%s: the table's foreign key %s depends on it, and "
                        "DuckDB can't drop a column of a table that holds a foreign key, or "
                        "drop the key. Set the key's enforcement to test in the model, "
                        "recreate %s without it (CREATE TABLE ... AS SELECT * FROM %s, drop "
                        "the table and rename the copy; the next apply restores its other "
                        "keys), and plan again." % (rk, column, name, rk, rk)))
    return out


def _write_refusal_plan(p, refusals, target_dir, repo_root):
    mt = _dep("manifest_types", repo_root)
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    _write_json(os.path.join(target_dir, "plan.json"), {
        "metadata": mt.new_metadata(),
        "project_name": _get(p, "project_name"),
        "target_name": _get(p, "target_name"),
        "adapter_type": _get(p, "adapter_type"),
        "refusals": refusals,
    })


# ---------------------------------------------------------------------------
# Preflight
# ---------------------------------------------------------------------------

def _preflight(p, manifest, catalog, conn, dialect, sample_size, repo_root):
    mt = _dep("manifest_types", repo_root)
    it = _dep("integrity_tests", repo_root)
    nodes = _get(manifest, "nodes")
    enforcement = _get(p, "enforcement")
    tables = {mt.relation_key(n).lower() for n in _get(catalog, "nodes").values()}
    targets = set()

    def add(uid, name, not_null):
        if mt.relation_key(nodes[uid]).lower() in tables:
            targets.add((uid, name, not_null))

    for step in _get(p, "steps"):
        uid = _get(step, "unique_id")
        kind = _get(step, "kind")
        modes = _get(enforcement, uid, {})
        if kind == "add_constraint":
            for r in _get(step, "reasons"):
                constraint = _get(r, "constraint")
                if _get(modes, constraint) == "native":
                    add(uid, constraint, False)
        elif kind == "alter_column_nullable":
            for r in _get(step, "reasons"):
                if _get(_get(r, "detail"), "nullable") is False:
                    add(uid, _get(r, "column"), True)
        elif kind == "rebuild_table":
            for constraint, mode in modes.items():
                if mode == "native":
                    add(uid, constraint, False)
            for col in _get(nodes.get(uid), "columns", []):
                if not _get(col, "nullable"):
                    add(uid, _get(col, "name"), True)

    entities = sorted({t[0] for t in targets})
    tests = it.build_tests(manifest, enforcement, dialect, select=entities,
                           include_native=True, repo_root=repo_root)
    chosen = [t for t in tests
              if (_get(t, "unique_id"), _get(t, "constraint"), _get(t, "kind") == "not_null")
              in targets]
    run = it.run_tests(chosen, conn, dialect, sample_size=sample_size)
    results = _get(run, "results")
    violated = 0
    for r in results:
        rk = mt.relation_key(nodes[_get(r, "unique_id")])
        status = _get(r, "status")
        if status == "fail":
            violated += 1
            print("Preflight: %s existing rows violate %s on %s"
                  % (_get(r, "failures"), _get(r, "constraint"), rk))
            for row in _get(r, "sample"):
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print("Preflight: could not check %s on %s: %s"
                  % (_get(r, "constraint"), rk, _get(r, "message")))
    print("Preflight: %d constraint(s) checked, %d violated" % (len(results), violated))
    return violated > 0


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

_SECRET_MARKERS = ("password", "secret", "token", "passphrase", "keyfile_json")


def _profiles_dir(args, ctx):
    given = getattr(args, "profiles_dir", None)
    if given:
        return os.path.abspath(given)
    candidates = [os.environ.get("DMT_PROFILES_DIR"), _get(ctx, "project_dir"),
                  os.path.join(os.path.expanduser("~"), ".dmt"),
                  os.path.join(os.path.expanduser("~"), ".dbt")]
    for d in candidates:
        if d and os.path.isfile(os.path.join(d, "profiles.yml")):
            return os.path.abspath(d)
    return None


def _cmd_debug(args, repo_root):
    mt = _dep("manifest_types", repo_root)
    _ct, ctx = _setup(args, repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    print("dmt version: %s" % mt.dmt_version())
    print("project: %s" % _get(project, "name"))
    print("project directory: %s" % _get(ctx, "project_dir"))
    print("profiles directory: %s" % _profiles_dir(args, ctx))
    print("profile: %s" % _get(target, "profile_name"))
    print("target: %s" % _get(target, "target_name"))
    print("  type: %s" % _get(target, "type"))
    print("  schema: %s" % _get(target, "schema"))
    print("  database: %s" % _get(target, "database"))
    print("  credentials:")
    for k, v in _get(target, "credentials").items():
        shown = "***" if any(m in str(k).lower() for m in _SECRET_MARKERS) else v
        print("    %s: %s" % (k, shown))
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    try:
        conn = _dep("connectors", repo_root).connect(target, repo_root=repo_root)
        try:
            conn.query(sql)
        finally:
            conn.close()
    except Exception as exc:  # the connection test reports any failure
        print("Connection test: FAILED %s" % exc)
        return 4
    print("Connection test: OK")
    return 0


def _print_plan(p, mp):
    text = mp.render_sql(p)
    if text:
        print(text.rstrip("\n"))
    for warning in _get(p, "warnings"):
        print("Warning: %s" % warning)
    if _get(p, "steps"):
        s = _get(p, "summary")
        print("Plan: %s to add, %s safe, %s destructive"
              % (_get(s, "additive"), _get(s, "safe"), _get(s, "destructive")))
    else:
        print("No changes.")


def _cmd_plan(args, repo_root):
    ct, ctx = _setup(args, repo_root)
    manifest = _compile(ct, ctx, repo_root)
    if manifest is None:
        return 1
    mt = _dep("manifest_types", repo_root)
    mp = _dep("migration_planner", repo_root)
    select = _selection(args, manifest, repo_root)
    dialect = _get(ctx, "dialect")
    target = _get(ctx, "target")
    target_dir = _get(ctx, "target_dir")
    conn = None if args.offline else _dep("connectors", repo_root).connect(target, repo_root=repo_root)
    try:
        if conn is None:
            catalog = mt.Manifest(metadata=mt.new_metadata(), adapter_type=_get(target, "type"))
        else:
            catalog = _catalog(conn, ctx, manifest, repo_root)
        previous = _previous(args, conn, ctx, repo_root)
        try:
            p = mp.plan(manifest, catalog, dialect, previous=previous, select=select,
                        repo_root=repo_root)
        except mp.PlanError as exc:
            _print_messages(exc)
            return 1
        if conn is not None:
            refusals = _refusals(p, manifest, catalog, conn, dialect, repo_root)
            if refusals:
                for r in refusals:
                    print(_refusal_line(r), file=sys.stderr)
                _write_refusal_plan(p, refusals, target_dir, repo_root)
                return 2
        mp.write_plan(p, target_dir)
        _print_plan(p, mp)
        if args.preflight and _preflight(p, manifest, catalog, conn, dialect,
                                         args.sample_size or 5, repo_root):
            return 1
        if args.detailed_exitcode:
            return 2 if _get(p, "steps") else 0
        return 0
    finally:
        if conn is not None:
            conn.close()


def _group_status(statuses):
    if "error" in statuses:
        return "error"
    if "rolled_back" in statuses:
        return "rolled_back"
    if "skipped" in statuses:
        return "skipped"
    return "success"


def _cmd_apply(args, repo_root):
    start = time.monotonic()
    ct, ctx = _setup(args, repo_root)
    manifest = _compile(ct, ctx, repo_root)
    if manifest is None:
        return 1
    mp = _dep("migration_planner", repo_root)
    de = _dep("deploy_executor", repo_root)
    select = _selection(args, manifest, repo_root)
    dialect = _get(ctx, "dialect")
    target = _get(ctx, "target")
    target_dir = _get(ctx, "target_dir")
    project = _get(ctx, "project")

    def refuse(lines):
        for line in lines:
            print(line, file=sys.stderr)
        _write_run_results(target_dir, _run_results("apply", "refused", [], _elapsed(start),
                                                    repo_root))
        return 2

    if args.plan:
        with open(args.plan, encoding="utf-8") as f:
            saved_data = json.load(f)
        if "refusals" in saved_data:
            return refuse([_refusal_line(r) for r in saved_data["refusals"]])

    conn = _dep("connectors", repo_root).connect(target, repo_root=repo_root)
    try:
        catalog = _catalog(conn, ctx, manifest, repo_root)
        previous = _previous(args, conn, ctx, repo_root)
        try:
            fresh = mp.plan(manifest, catalog, dialect, previous=previous, select=select,
                            repo_root=repo_root)
        except mp.PlanError as exc:
            _print_messages(exc)
            return 1
        refusals = _refusals(fresh, manifest, catalog, conn, dialect, repo_root)
        if refusals:
            return refuse([_refusal_line(r) for r in refusals])
        p = fresh
        if args.plan:
            p = mp.read_plan(args.plan)
            if [_get(s, "sql") for s in _get(p, "steps")] != [_get(s, "sql") for s in _get(fresh, "steps")]:
                return refuse(["plan is stale: re-run dmt plan"])
        if args.preflight and _preflight(p, manifest, catalog, conn, dialect,
                                         args.sample_size or 5, repo_root):
            return refuse(["Apply refused: existing rows violate constraints the plan would enforce"])
        try:
            result = de.apply(p, conn, dialect, manifest=manifest,
                              audit_schema=_audit_schema(ctx),
                              allow_destructive=args.allow_destructive,
                              hooks_start=_get(project, "on_apply_start"),
                              hooks_end=_get(project, "on_apply_end"),
                              break_lock=args.break_lock, repo_root=repo_root)
        except (de.PolicyRefused, de.LockHeld):
            refuse([])
            raise

        step_results = _get(result, "steps")
        by_index = {_get(s, "index"): s for s in step_results}
        groups = mp.group_steps(_get(p, "steps"))
        statuses = []
        for g in groups:
            st = _group_status({_get(by_index.get(_get(s, "index")), "status")
                                for s in _get(g, "steps")})
            statuses.append(st)
            print("%s %s %s" % (_get(g, "label"), st, _get(g, "description")))

        status = _get(result, "status")
        if status == "success":
            print("Apply complete: %d change(s)" % len(groups))
        elif status == "partial":
            validate = [st for g, st in zip(groups, statuses)
                        if _get(_get(g, "steps")[0], "phase") == "validate"]
            failed = [st for st in validate if st != "success"]
            print("Apply partly complete: %d of %d constraint validation(s) failed; those "
                  "constraints are in place but existing rows were not checked"
                  % (len(failed), len(validate)))
        else:
            bad = next((s for s in step_results if _get(s, "status") == "error"), None)
            print("Apply failed at step %s: %s" % (_get(bad, "index"), _get(bad, "message")))

        results = [{"index": _get(s, "index"), "kind": _get(s, "kind"),
                    "unique_id": _get(s, "unique_id"), "status": _get(s, "status"),
                    "message": _get(s, "message"), "duration_ms": _get(s, "duration_ms"),
                    "sql": _get(s, "sql")} for s in step_results]
        rr_status = status
        code = 0 if status == "success" else 1
        if status == "success" and _get(p, "steps") and not args.skip_convergence_check:
            catalog_after = _catalog(conn, ctx, manifest, repo_root)
            again = mp.plan(manifest, catalog_after, dialect, previous=manifest, select=select,
                            repo_root=repo_root)
            again_groups = mp.group_steps(_get(again, "steps"))
            if again_groups:
                print("Apply did not converge: a fresh plan still has %d change(s):"
                      % len(again_groups))
                for g in again_groups:
                    print("  %s %s" % (_get(g, "label"), _get(g, "description")))
                rr_status = "not_converged"
                code = 1
            else:
                print("Converged: a fresh plan has no changes.")
        _write_run_results(target_dir, _run_results("apply", rr_status, results,
                                                    _elapsed(start), repo_root))
        return code
    finally:
        conn.close()


def _cmd_test(args, repo_root):
    start = time.monotonic()
    ct, ctx = _setup(args, repo_root)
    manifest = _compile(ct, ctx, repo_root)
    if manifest is None:
        return 1
    select = _selection(args, manifest, repo_root)
    chosen = None if select is None else set(select)
    dialect = _get(ctx, "dialect")
    target = _get(ctx, "target")
    target_dir = _get(ctx, "target_dir")
    dc = _dep("dialect_core", repo_root)
    caps = _get(dialect, "capabilities")
    modes = {uid: _get(dc.resolve_enforcement(node, caps, strict=False), "modes")
             for uid, node in _get(manifest, "nodes").items()
             if _get(node, "resource_type") == "entity" and (chosen is None or uid in chosen)}
    if args.fixtures:
        return _run_fixture_tests(ctx, manifest, modes, select, start, repo_root)

    it = _dep("integrity_tests", repo_root)
    tests = it.build_tests(manifest, modes, dialect, select=select, include_native=args.all,
                           repo_root=repo_root)
    conn = _dep("connectors", repo_root).connect(target, repo_root=repo_root)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _get(run, "results")
    for r in results:
        status = _get(r, "status")
        if status == "pass":
            print("PASS %s" % _get(r, "name"))
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (_get(r, "name"), _get(r, "failures")))
        else:
            print("ERROR %s: %s" % (_get(r, "name"), _get(r, "message")))
    s = _get(run, "summary")
    print("Tests: %s passed, %s failed, %s errored"
          % (_get(s, "pass"), _get(s, "fail"), _get(s, "error")))
    _write_run_results(target_dir, _run_results("test", _get(run, "status"),
                                                [_as_dict(r) for r in results],
                                                _elapsed(start), repo_root))
    return 1 if _get(run, "status") == "fail" else 0


def _run_fixture_tests(ctx, manifest, modes, select, start, repo_root):
    cf = _dep("constraint_fixtures", repo_root)
    project = _get(ctx, "project")
    try:
        fixtures = cf.load_fixtures(_get(ctx, "project_dir"), _get(project, "fixture_paths"),
                                    manifest)
    except cf.FixtureError as exc:
        _print_messages(exc)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _dep("connectors", repo_root).connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, _get(ctx, "dialect"),
                              select=select, repo_root=repo_root)
    finally:
        conn.close()
    results = _get(run, "results")
    for r in results:
        status = _get(r, "status")
        if status == "pass":
            print("PASS %s (%s)" % (_get(r, "name"), _get(r, "message")))
        elif status == "fail":
            print("FAIL %s: %s" % (_get(r, "name"), _get(r, "message")))
        else:
            print("ERROR %s: %s" % (_get(r, "name"), _get(r, "message")))
    s = _get(run, "summary")
    print("Fixtures: %s passed, %s failed, %s errored"
          % (_get(s, "pass"), _get(s, "fail"), _get(s, "error")))
    _write_run_results(_get(ctx, "target_dir"),
                       _run_results("test", _get(run, "status"),
                                    [_as_dict(r) for r in results], _elapsed(start), repo_root))
    return 1 if _get(run, "status") == "fail" else 0


def _cmd_unlock(args, repo_root):
    _ct, ctx = _setup(args, repo_root)
    de = _dep("deploy_executor", repo_root)
    conn = _dep("connectors", repo_root).connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        n = de.release_lock(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                            _get(_get(ctx, "project"), "name"),
                            _get(_get(ctx, "target"), "target_name"), repo_root=repo_root)
    finally:
        conn.close()
    print("Released %s lock(s)" % n)
    return 0


_VERBS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _main(argv, repo_root):
    if not argv or argv[0] not in _VERBS:
        sys.stderr.write(_USAGE)
        return 3
    verb = argv[0]
    ct = _dep("compile_task", repo_root)
    args = _build_parser(verb, ct).parse_args(argv[1:])
    if verb == "plan" and args.preflight and args.offline:
        print("--preflight needs a connection; it cannot be combined with --offline",
              file=sys.stderr)
        return 3
    return _VERBS[verb](args, repo_root)


def main(argv, *, repo_root=None):
    try:
        return _main(list(argv), repo_root)
    except _ParserExit as exc:
        return exc.status
    except Exception as exc:
        names = _names(exc)
        if names & {"ConfigError", "SelectorError"}:
            code = 3
        elif "ConnectionFailed" in names:
            code = 4
        elif names & {"PolicyRefused", "LockHeld"}:
            code = 2
        else:
            code = 1
        print("error: %s" % exc, file=sys.stderr)
        return code
