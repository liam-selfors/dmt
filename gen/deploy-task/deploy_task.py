"""dmt verbs that touch a warehouse: debug, plan, apply, test and unlock."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time

VERBS = ("debug", "plan", "apply", "test", "unlock")

USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"

SECRET_MARKERS = ("password", "secret", "token", "passphrase", "private_key",
                  "keyfile_json", "dsn")

EXIT_CODES = {"ConfigError": 3, "SelectorError": 3, "ConnectionFailed": 4,
              "PolicyRefused": 2, "LockHeld": 2}

REFERENCED_CHANGE_KINDS = ("rebuild_table", "rename_table", "rename_column",
                           "drop_column", "alter_column_type", "alter_column_nullable")

HELP = {
    "select": "Include the entities these selectors match (repeatable)",
    "exclude": "Leave out the entities these selectors match (repeatable)",
    "state": "Read the previous manifest from DIR/manifest.json instead of the audit table",
    "offline": "Plan against an empty catalog without connecting",
    "detailed_exitcode": "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)",
    "preflight": "Count existing rows that violate each constraint the plan would enforce, "
                 "and stop before applying if any do",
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
# --------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(module, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, module, "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(module)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module, path, submodule_search_locations=locations)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module] = mod
    spec.loader.exec_module(mod)
    return mod


class _Deps:
    def __init__(self, repo_root):
        self.root = repo_root

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        mod = _load(name, name.replace("_", "-"), self.root)
        setattr(self, name, mod)
        return mod


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_dict(obj):
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    return dict(obj)


# --------------------------------------------------------------------------
# Argument parsing
# --------------------------------------------------------------------------

class _Exit(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _Parser(argparse.ArgumentParser):
    def exit(self, status=0, message=None):
        raise _Exit(status)

    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: error: {message}\n")
        raise _Exit(3)


def _positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _parser(verb, compile_task):
    p = _Parser(prog=f"dmt {verb}", allow_abbrev=False)
    compile_task.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", nargs="+", action="extend", default=None,
                       metavar="S", help=HELP["select"])
        p.add_argument("--exclude", nargs="+", action="extend", default=None,
                       metavar="S", help=HELP["exclude"])
    if verb in ("plan", "apply"):
        p.add_argument("--state", metavar="DIR", default=None, help=HELP["state"])
    if verb == "plan":
        p.add_argument("--offline", action="store_true", help=HELP["offline"])
        p.add_argument("--detailed-exitcode", action="store_true",
                       help=HELP["detailed_exitcode"])
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true", help=HELP["preflight"])
    if verb == "apply":
        p.add_argument("--skip-convergence-check", action="store_true",
                       help=HELP["skip_convergence_check"])
        p.add_argument("--allow-destructive", action="store_true",
                       help=HELP["allow_destructive"])
        p.add_argument("--plan", dest="plan_file", metavar="FILE", default=None,
                       help=HELP["plan"])
        p.add_argument("--break-lock", action="store_true", help=HELP["break_lock"])
    if verb == "test":
        p.add_argument("--all", action="store_true", help=HELP["all"])
        p.add_argument("--fixtures", action="store_true", help=HELP["fixtures"])
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", type=_positive_int, default=None, metavar="N",
                       help=HELP["sample_size"])
    return p


def _exit_code(exc):
    for cls in type(exc).__mro__:
        if cls.__name__ in EXIT_CODES:
            return EXIT_CODES[cls.__name__]
    return 1


def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in VERBS:
        sys.stderr.write(USAGE)
        return 3
    verb = argv[0]
    deps = _Deps(repo_root)
    try:
        try:
            args = _parser(verb, deps.compile_task).parse_args(argv[1:])
        except _Exit as exc:
            return exc.code
        if verb == "plan" and args.preflight and args.offline:
            sys.stderr.write("--preflight needs a connection; it cannot be combined with --offline\n")
            return 3
        return COMMANDS[verb](args, deps)
    except Exception as exc:
        sys.stderr.write(f"error: {exc}\n")
        return _exit_code(exc)


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------

def _context(args, deps):
    return deps.compile_task.build_context(args, needs_target=True, repo_root=deps.root)


def _compile(ctx, deps):
    outcome = deps.compile_task.compile_context(ctx, repo_root=deps.root)
    if not _g(outcome, "ok"):
        deps.compile_task.print_diagnostics(_g(outcome, "diagnostics"), sys.stderr)
        return None
    return _g(outcome, "manifest")


def _connect(ctx, deps):
    return deps.connectors.connect(_g(ctx, "target"), repo_root=deps.root)


def _audit_schema(ctx):
    defaults = _g(_g(ctx, "project"), "defaults")
    return _g(defaults, "audit_schema") or _g(_g(ctx, "target"), "schema")


def _selection(args, manifest, previous, deps):
    if args.select or args.exclude:
        return deps.selector_engine.select(manifest, args.select, args.exclude,
                                           previous=previous, repo_root=deps.root)
    return None


def _introspect(conn, ctx, manifest, deps):
    ci = deps.catalog_introspector
    return ci.introspect(conn, _g(ctx, "dialect"), ci.schemas_for(manifest, extra=[]),
                         database=_g(_g(ctx, "target"), "database"), repo_root=deps.root)


def _make_plan(args, ctx, manifest, conn, deps):
    mt = deps.manifest_types
    state_manifest = (deps.state_compare.load_state(args.state, repo_root=deps.root)
                      if args.state else None)
    selection = _selection(args, manifest, state_manifest, deps)
    target = _g(ctx, "target")
    if conn is None:
        catalog = mt.Manifest(metadata=mt.new_metadata(), adapter_type=_g(target, "type"))
    else:
        catalog = _introspect(conn, ctx, manifest, deps)
    if args.state or conn is None:
        previous = state_manifest
    else:
        previous = deps.deploy_executor.read_previous(
            conn, _g(ctx, "dialect"), _audit_schema(ctx), _g(_g(ctx, "project"), "name"),
            _g(target, "target_name"), repo_root=deps.root)
    p = deps.migration_planner.plan(manifest, catalog, _g(ctx, "dialect"), previous=previous,
                                    select=selection, repo_root=deps.root)
    return catalog, selection, p


def _print_messages(exc):
    for message in _g(exc, "messages"):
        sys.stderr.write(f"{message}\n")


def _run_results(command, status, results, elapsed_seconds, manifest_types):
    return {"metadata": manifest_types.new_metadata(), "command": command,
            "status": status, "elapsed_seconds": elapsed_seconds, "results": results}


def run_results(command, status, results, elapsed_seconds):
    mt = _load("manifest_types", "manifest-types", None)
    return _run_results(command, status, results, elapsed_seconds, mt)


def _write_run_results(target_dir, command, status, results, start, deps):
    data = _run_results(command, status, results, time.monotonic() - start,
                        deps.manifest_types)
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
        fh.write("\n")


# --------------------------------------------------------------------------
# Refusals (E501, E502)
# --------------------------------------------------------------------------

def _refusal(code, relation_key, column, path, message):
    return {"code": code, "relation_key": relation_key, "column": column,
            "path": path, "message": message}


def _column(node, name):
    return next((c for c in _g(node, "columns")
                 if str(_g(c, "name")).lower() == str(name).lower()), None)


def _refusals(p, manifest, catalog, conn, ctx, deps):
    mt = deps.manifest_types
    dialect = _g(ctx, "dialect")
    steps = _g(p, "steps")
    nodes = _g(manifest, "nodes")
    cat_by_key = {mt.relation_key(n).lower(): n for n in _g(catalog, "nodes").values()}
    renamed = {_g(s, "unique_id") for s in steps for r in _g(s, "reasons")
               if _g(r, "kind") == "rename_table"}

    def old_key(uid):
        node = nodes[uid]
        key = mt.relation_key(node)
        if uid in renamed:
            key = key.rsplit(".", 1)[0] + "." + _g(node, "renamed_from")
        return key.lower()

    refusals = []
    seen = set()
    has_rows = {}
    for s in steps:
        uid = _g(s, "unique_id")
        for r in _g(s, "reasons"):
            if _g(r, "kind") != "add_column" or not _g(_g(r, "detail"), "requires_empty_table"):
                continue
            col_name = _g(r, "column")
            node = nodes[uid]
            if _g(_column(node, col_name), "identity") or (uid, col_name) in seen:
                continue
            seen.add((uid, col_name))
            key = old_key(uid)
            if key not in has_rows:
                relation = dialect.relation(cat_by_key[key])
                rows = conn.query(dialect.limit_query(f"SELECT 1 AS dmt_row FROM {relation}", 1))
                has_rows[key] = bool(rows)
            if has_rows[key]:
                rk = mt.relation_key(node)
                refusals.append(_refusal(
                    "E501", rk, col_name, _g(node, "original_file_path"),
                    f"Cannot add {rk}.{col_name}: the table has rows, and the column is not "
                    f"nullable and has no default. Give it a default, or add it as nullable, "
                    f"fill it, and then set nullable: false."))

    if _g(_g(dialect, "capabilities"), "index_blocks_alter"):
        refusals.extend(_fk_refusals(steps, nodes, cat_by_key, old_key, mt))
    return refusals


def _fk_refusals(steps, nodes, cat_by_key, old_key, mt):
    dropped = {_g(s, "relation_key").lower() for s in steps if _g(s, "kind") == "drop_table"}
    desired_by_key = {old_key(uid): uid for uid, n in nodes.items()
                      if _g(n, "resource_type") == "entity"}

    def desired_node(key):
        return nodes.get(desired_by_key.get(key))

    def desired_rk(key):
        node = desired_node(key)
        return mt.relation_key(node) if node is not None else mt.relation_key(cat_by_key[key])

    def ref_key(fk):
        return str(_g(fk, "ref_unique_id")).split(".", 1)[1].lower()

    def fk_name(holder_key, fk):
        node = desired_node(holder_key)
        cols = [str(c).lower() for c in _g(fk, "columns")]
        for dfk in (_g(node, "foreign_keys") if node is not None else []):
            if ([str(c).lower() for c in _g(dfk, "columns")] == cols
                    and desired_by_key.get(ref_key(fk)) == _g(dfk, "ref_unique_id")):
                return _g(dfk, "name")
        return _g(fk, "name")

    refusals = []
    seen = set()
    for s in steps:
        uid = _g(s, "unique_id")
        ckey = old_key(uid) if uid in nodes else _g(s, "relation_key").lower()
        table = cat_by_key.get(ckey)
        if table is None:
            continue
        if _g(s, "kind") == "rebuild_table":
            changes = [("rebuild_table", None)]
        else:
            changes = [(_g(r, "kind"), _g(r, "column")) for r in _g(s, "reasons")]
        node = desired_node(ckey)
        path = _g(node, "original_file_path") if node is not None else None
        rk = desired_rk(ckey)
        for kind, column in changes:
            column = None if kind in ("rebuild_table", "rename_table") else column
            referenced = kind in REFERENCED_CHANGE_KINDS or (
                kind == "add_column" and not _g(_column(node, column), "nullable"))
            if referenced:
                for okey, other in cat_by_key.items():
                    if okey == ckey or okey in dropped:
                        continue
                    for fk in _g(other, "foreign_keys"):
                        if ref_key(fk) != ckey:
                            continue
                        name = fk_name(okey, fk)
                        if (ckey, okey, name) in seen:
                            continue
                        seen.add((ckey, okey, name))
                        ork = desired_rk(okey)
                        refusals.append(_refusal(
                            "E502", rk, column, path,
                            f"Cannot change {rk}: the foreign key {name} of {ork} depends on it, "
                            f"and DuckDB can't alter or rebuild a table that a foreign key depends "
                            f"on, or drop the key. Set the key's enforcement to test in the model, "
                            f"recreate {ork} without it (CREATE TABLE ... AS SELECT * FROM {ork}, "
                            f"drop the table and rename the copy; the next apply restores its "
                            f"other keys), and plan again."))
            if kind == "drop_column":
                for fk in _g(table, "foreign_keys"):
                    name = fk_name(ckey, fk)
                    if (ckey, ckey, name) in seen:
                        continue
                    seen.add((ckey, ckey, name))
                    refusals.append(_refusal(
                        "E502", rk, column, path,
                        f"Cannot drop {rk}.{column}: the table's foreign key {name} depends on "
                        f"it, and DuckDB can't drop a column of a table that holds a foreign key, "
                        f"or drop the key. Set the key's enforcement to test in the model, "
                        f"recreate {rk} without it (CREATE TABLE ... AS SELECT * FROM {rk}, drop "
                        f"the table and rename the copy; the next apply restores its other keys), "
                        f"and plan again."))
    return refusals


def _print_refusals(refusals):
    for r in refusals:
        path = _g(r, "path")
        prefix = f"{path}: " if path else ""
        sys.stderr.write(f"{prefix}error {_g(r, 'code')}: {_g(r, 'message')}\n")


def _write_refused_plan(p, refusals, target_dir, deps):
    os.makedirs(target_dir, exist_ok=True)
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    data = {"metadata": deps.manifest_types.new_metadata(),
            "project_name": _g(p, "project_name"), "target_name": _g(p, "target_name"),
            "adapter_type": _g(p, "adapter_type"), "refusals": refusals}
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


# --------------------------------------------------------------------------
# Preflight
# --------------------------------------------------------------------------

def _preflight(p, manifest, catalog, conn, ctx, args, deps):
    mt = deps.manifest_types
    it = deps.integrity_tests
    dialect = _g(ctx, "dialect")
    nodes = _g(manifest, "nodes")
    enforcement = _g(p, "enforcement")
    targets = set()
    for s in _g(p, "steps"):
        uid = _g(s, "unique_id")
        kind = _g(s, "kind")
        modes = _g(enforcement, uid, {})
        if kind == "add_constraint":
            for r in _g(s, "reasons"):
                name = _g(r, "constraint")
                if _g(modes, name) == "native":
                    targets.add((uid, name, False))
        elif kind == "alter_column_nullable":
            for r in _g(s, "reasons"):
                if _g(_g(r, "detail"), "nullable") is False:
                    targets.add((uid, _g(r, "column"), True))
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name, False))
            for c in _g(nodes[uid], "columns"):
                if not _g(c, "nullable"):
                    targets.add((uid, _g(c, "name"), True))
    cat_keys = {mt.relation_key(n).lower() for n in _g(catalog, "nodes").values()}
    entities = sorted({uid for uid, _, _ in targets
                       if mt.relation_key(nodes[uid]).lower() in cat_keys})
    tests = []
    if entities:
        tests = [t for t in it.build_tests(manifest, enforcement, dialect, select=entities,
                                           include_native=True, repo_root=deps.root)
                 if (_g(t, "unique_id"), _g(t, "constraint"), _g(t, "kind") == "not_null")
                 in targets]
    run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    violated = 0
    for r in _g(run, "results"):
        rk = mt.relation_key(nodes[_g(r, "unique_id")])
        status = _g(r, "status")
        if status == "fail":
            violated += 1
            print(f"Preflight: {_g(r, 'failures')} existing rows violate "
                  f"{_g(r, 'constraint')} on {rk}")
            for row in _g(r, "sample"):
                print(f"  {json.dumps(row, default=str)}")
        elif status == "error":
            print(f"Preflight: could not check {_g(r, 'constraint')} on {rk}: "
                  f"{_g(r, 'message')}")
    print(f"Preflight: {len(tests)} constraint(s) checked, {violated} violated")
    return violated > 0


# --------------------------------------------------------------------------
# Verbs
# --------------------------------------------------------------------------

def _profiles_dir(args, project_dir):
    explicit = getattr(args, "profiles_dir", None)
    if explicit:
        return os.path.abspath(explicit)
    env = os.environ.get("DMT_PROFILES_DIR")
    if env:
        return os.path.abspath(env)
    candidates = [project_dir, os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")]
    return next((d for d in candidates if os.path.isfile(os.path.join(d, "profiles.yml"))),
                project_dir)


def _cmd_debug(args, deps):
    ctx = _context(args, deps)
    project = _g(ctx, "project")
    target = _g(ctx, "target")
    project_dir = _g(ctx, "project_dir")
    print(f"dmt version: {deps.manifest_types.dmt_version()}")
    print(f"project: {_g(project, 'name')}")
    print(f"project directory: {project_dir}")
    print(f"profiles directory: {_profiles_dir(args, project_dir)}")
    print(f"profile: {_g(target, 'profile_name')}")
    print(f"target: {_g(target, 'target_name')}")
    print(f"  type: {_g(target, 'type')}")
    print(f"  schema: {_g(target, 'schema')}")
    print(f"  database: {_g(target, 'database')}")
    print("  credentials:")
    for key, value in _g(target, "credentials").items():
        secret = any(m in str(key).lower() for m in SECRET_MARKERS)
        print(f"    {key}: {'***' if secret else value}")
    sql = "SELECT 1 FROM DUAL" if _g(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = _connect(ctx, deps)
        conn.query(sql)
    except Exception as exc:
        print(f"Connection test: FAILED {exc}")
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _cmd_plan(args, deps):
    ctx = _context(args, deps)
    manifest = _compile(ctx, deps)
    if manifest is None:
        return 1
    conn = None if args.offline else _connect(ctx, deps)
    try:
        return _plan_body(args, ctx, manifest, conn, deps)
    finally:
        if conn is not None:
            conn.close()


def _plan_body(args, ctx, manifest, conn, deps):
    mp = deps.migration_planner
    try:
        catalog, _selected, p = _make_plan(args, ctx, manifest, conn, deps)
    except mp.PlanError as exc:
        _print_messages(exc)
        return 1
    target_dir = _g(ctx, "target_dir")
    if conn is not None:
        refusals = _refusals(p, manifest, catalog, conn, ctx, deps)
        if refusals:
            _print_refusals(refusals)
            _write_refused_plan(p, refusals, target_dir, deps)
            return 2
    mp.write_plan(p, target_dir)
    sql = mp.render_sql(p)
    if sql:
        print(sql.rstrip("\n"))
    for warning in _g(p, "warnings"):
        print(f"Warning: {warning}")
    steps = _g(p, "steps")
    if steps:
        summary = _g(p, "summary")
        print(f"Plan: {_g(summary, 'additive')} to add, {_g(summary, 'safe')} safe, "
              f"{_g(summary, 'destructive')} destructive")
    else:
        print("No changes.")
    if args.preflight and _preflight(p, manifest, catalog, conn, ctx, args, deps):
        return 1
    if args.detailed_exitcode and steps:
        return 2
    return 0


def _refuse(message, target_dir, start, deps):
    sys.stderr.write(f"error: {message}\n")
    _write_run_results(target_dir, "apply", "refused", [], start, deps)
    return 2


def _group_status(statuses):
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _step_dict(r):
    return {"index": _g(r, "index"), "kind": _g(r, "kind"), "unique_id": _g(r, "unique_id"),
            "status": _g(r, "status"), "message": _g(r, "message"),
            "duration_ms": _g(r, "duration_ms"), "sql": _g(r, "sql")}


def _cmd_apply(args, deps):
    start = time.monotonic()
    ctx = _context(args, deps)
    manifest = _compile(ctx, deps)
    if manifest is None:
        return 1
    target_dir = _g(ctx, "target_dir")
    if args.plan_file:
        with open(args.plan_file, encoding="utf-8") as fh:
            saved = json.load(fh)
        if saved.get("refusals"):
            _print_refusals(saved["refusals"])
            _write_run_results(target_dir, "apply", "refused", [], start, deps)
            return 2
    conn = _connect(ctx, deps)
    try:
        return _apply_body(args, ctx, manifest, conn, deps, start)
    finally:
        conn.close()


def _apply_body(args, ctx, manifest, conn, deps, start):
    mp = deps.migration_planner
    de = deps.deploy_executor
    dialect = _g(ctx, "dialect")
    target_dir = _g(ctx, "target_dir")
    try:
        catalog, selection, p = _make_plan(args, ctx, manifest, conn, deps)
    except mp.PlanError as exc:
        _print_messages(exc)
        return 1
    refusals = _refusals(p, manifest, catalog, conn, ctx, deps)
    if refusals:
        _print_refusals(refusals)
        _write_run_results(target_dir, "apply", "refused", [], start, deps)
        return 2
    if args.plan_file:
        saved = mp.read_plan(args.plan_file)
        if [_g(s, "sql") for s in _g(saved, "steps")] != [_g(s, "sql") for s in _g(p, "steps")]:
            return _refuse("plan is stale: re-run dmt plan", target_dir, start, deps)
        p = saved
    if args.preflight and _preflight(p, manifest, catalog, conn, ctx, args, deps):
        return _refuse("Apply refused: existing rows violate constraints the plan would enforce",
                       target_dir, start, deps)
    project = _g(ctx, "project")
    try:
        result = de.apply(p, conn, dialect, manifest=manifest, audit_schema=_audit_schema(ctx),
                          allow_destructive=args.allow_destructive,
                          hooks_start=_g(project, "on_apply_start"),
                          hooks_end=_g(project, "on_apply_end"),
                          break_lock=args.break_lock, repo_root=deps.root)
    except (de.PolicyRefused, de.LockHeld):
        _write_run_results(target_dir, "apply", "refused", [], start, deps)
        raise
    step_results = _g(result, "steps")
    by_index = {_g(r, "index"): r for r in step_results}
    steps = _g(p, "steps")
    groups = mp.group_steps(steps)
    statuses = []
    for g in groups:
        status = _group_status([_g(by_index.get(_g(s, "index")), "status")
                                for s in _g(g, "steps")])
        statuses.append(status)
        print(f"{_g(g, 'label')} {status} {_g(g, 'description')}")
    status = _g(result, "status")
    results = [_step_dict(r) for r in step_results]
    if status == "success":
        print(f"Apply complete: {len(groups)} change(s)")
        if steps and not args.skip_convergence_check:
            status = _converge(ctx, manifest, selection, conn, deps)
        code = 0 if status == "success" else 1
    elif status == "partial":
        validate = [st for g, st in zip(groups, statuses)
                    if _g(_g(g, "steps")[0], "phase") == "validate"]
        failed = sum(1 for st in validate if st != "success")
        print(f"Apply partly complete: {failed} of {len(validate)} constraint validation(s) "
              f"failed; those constraints are in place but existing rows were not checked")
        code = 1
    else:
        failed_step = next(r for r in step_results if _g(r, "status") == "error")
        print(f"Apply failed at step {_g(failed_step, 'index')}: {_g(failed_step, 'message')}")
        code = 1
    _write_run_results(target_dir, "apply", status, results, start, deps)
    return code


def _converge(ctx, manifest, selection, conn, deps):
    mp = deps.migration_planner
    catalog = _introspect(conn, ctx, manifest, deps)
    fresh = mp.plan(manifest, catalog, _g(ctx, "dialect"), previous=manifest,
                    select=selection, repo_root=deps.root)
    fresh_steps = _g(fresh, "steps")
    if fresh_steps:
        groups = mp.group_steps(fresh_steps)
        print(f"Apply did not converge: a fresh plan still has {len(groups)} change(s):")
        for g in groups:
            print(f"  {_g(g, 'label')} {_g(g, 'description')}")
        return "not_converged"
    print("Converged: a fresh plan has no changes.")
    return "success"


def _modes(manifest, selection, ctx, deps):
    capabilities = _g(_g(ctx, "dialect"), "capabilities")
    return {uid: _g(deps.dialect_core.resolve_enforcement(node, capabilities, strict=False),
                    "modes")
            for uid, node in _g(manifest, "nodes").items()
            if _g(node, "resource_type") == "entity"
            and (selection is None or uid in selection)}


def _cmd_test(args, deps):
    start = time.monotonic()
    ctx = _context(args, deps)
    manifest = _compile(ctx, deps)
    if manifest is None:
        return 1
    dialect = _g(ctx, "dialect")
    selection = _selection(args, manifest, None, deps)
    modes = _modes(manifest, selection, ctx, deps)
    if args.fixtures:
        return _run_fixtures(ctx, manifest, modes, selection, deps, start)
    it = deps.integrity_tests
    tests = it.build_tests(manifest, modes, dialect, select=selection,
                           include_native=args.all, repo_root=deps.root)
    conn = _connect(ctx, deps)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    for r in _g(run, "results"):
        status = _g(r, "status")
        if status == "pass":
            print(f"PASS {_g(r, 'name')}")
        elif status == "fail":
            print(f"FAIL {_g(r, 'name')} ({_g(r, 'failures')} violating rows)")
        else:
            print(f"ERROR {_g(r, 'name')}: {_g(r, 'message')}")
    summary = _g(run, "summary")
    print(f"Tests: {_g(summary, 'pass')} passed, {_g(summary, 'fail')} failed, "
          f"{_g(summary, 'error')} errored")
    status = _g(run, "status")
    _write_run_results(_g(ctx, "target_dir"), "test", status,
                       [_as_dict(r) for r in _g(run, "results")], start, deps)
    return 1 if status == "fail" else 0


def _run_fixtures(ctx, manifest, modes, selection, deps, start):
    cf = deps.constraint_fixtures
    try:
        fixtures = cf.load_fixtures(_g(ctx, "project_dir"),
                                    _g(_g(ctx, "project"), "fixture_paths"), manifest)
    except cf.FixtureError as exc:
        _print_messages(exc)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _connect(ctx, deps)
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, _g(ctx, "dialect"),
                              select=selection, repo_root=deps.root)
    finally:
        conn.close()
    for r in _g(run, "results"):
        status = _g(r, "status")
        if status == "pass":
            print(f"PASS {_g(r, 'name')} ({_g(r, 'message')})")
        elif status == "fail":
            print(f"FAIL {_g(r, 'name')}: {_g(r, 'message')}")
        else:
            print(f"ERROR {_g(r, 'name')}: {_g(r, 'message')}")
    summary = _g(run, "summary")
    print(f"Fixtures: {_g(summary, 'pass')} passed, {_g(summary, 'fail')} failed, "
          f"{_g(summary, 'error')} errored")
    status = _g(run, "status")
    _write_run_results(_g(ctx, "target_dir"), "test", status,
                       [_as_dict(r) for r in _g(run, "results")], start, deps)
    return 1 if status == "fail" else 0


def _cmd_unlock(args, deps):
    ctx = _context(args, deps)
    conn = _connect(ctx, deps)
    try:
        n = deps.deploy_executor.release_lock(
            conn, _g(ctx, "dialect"), _audit_schema(ctx), _g(_g(ctx, "project"), "name"),
            _g(_g(ctx, "target"), "target_name"), repo_root=deps.root)
    finally:
        conn.close()
    print(f"Released {n} lock(s)")
    return 0


COMMANDS = {"debug": _cmd_debug, "plan": _cmd_plan, "apply": _cmd_apply,
            "test": _cmd_test, "unlock": _cmd_unlock}
