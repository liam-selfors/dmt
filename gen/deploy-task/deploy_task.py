"""Deploy task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time

_VERBS = ("debug", "plan", "apply", "test", "unlock")
_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"

_H_SELECT = "Include the entities these selectors match (repeatable)"
_H_EXCLUDE = "Leave out the entities these selectors match (repeatable)"
_H_STATE = "Read the previous manifest from DIR/manifest.json instead of the audit table"
_H_OFFLINE = "Plan against an empty catalog without connecting"
_H_DETAILED = "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)"
_H_PREFLIGHT = (
    "Count existing rows that violate each constraint the plan would enforce, "
    "and stop before applying if any do"
)
_H_SKIP_CONV = "Do not re-plan after a successful apply to confirm nothing is left to change"
_H_ALLOW_DESTRUCTIVE = "Allow steps that drop or rebuild objects or narrow types"
_H_PLAN = "Apply this saved plan.json, refused when it is stale"
_H_BREAK_LOCK = "Release a stale deploy lock before applying"
_H_ALL = "Also test constraints the target enforces natively, and NOT NULL columns"
_H_SAMPLE = "Violating rows to report per failing test (default: 5)"
_H_FIXTURES = "Run the project's constraint fixtures instead of the integrity tests"

_SECRET_PARTS = ("password", "passphrase", "secret", "token", "keyfile_json", "private_key", "dsn")

_E501_MESSAGE = (
    "Cannot add {rk}.{col}: the table has rows, and the column is not nullable "
    "and has no default. Give it a default, or add it as nullable, fill it, "
    "and then set nullable: false."
)


# ---------------------------------------------------------------------------
# Dependency loading and value access
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _dep(slug, name, repo_root):
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, name + ".py")
    if os.path.isfile(flat):
        path, search = flat, None
    else:
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _g(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


def _is(exc, *names):
    return any(c.__name__ in names for c in type(exc).__mro__)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _UsageError(Exception):
    pass


class _Exit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _Exit(status)


def _positive_int(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _make_parser(verb, ct):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", nargs="+", action="extend", metavar="S", help=_H_SELECT)
        p.add_argument("--exclude", nargs="+", action="extend", metavar="S", help=_H_EXCLUDE)
    if verb in ("plan", "apply"):
        p.add_argument("--state", metavar="DIR", help=_H_STATE)
    if verb == "plan":
        p.add_argument("--offline", action="store_true", help=_H_OFFLINE)
        p.add_argument("--detailed-exitcode", action="store_true", help=_H_DETAILED)
    if verb == "apply":
        p.add_argument("--allow-destructive", action="store_true", help=_H_ALLOW_DESTRUCTIVE)
        p.add_argument("--plan", metavar="FILE", help=_H_PLAN)
        p.add_argument("--break-lock", action="store_true", help=_H_BREAK_LOCK)
        p.add_argument("--skip-convergence-check", action="store_true", help=_H_SKIP_CONV)
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true", help=_H_PREFLIGHT)
    if verb == "test":
        p.add_argument("--all", action="store_true", help=_H_ALL)
        p.add_argument("--fixtures", action="store_true", help=_H_FIXTURES)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", type=_positive_int, metavar="N", help=_H_SAMPLE)
    return p


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in _VERBS:
        sys.stderr.write(_USAGE)
        return 3
    verb = argv[0]
    try:
        ct = _dep("compile-task", "compile_task", repo_root)
        parser = _make_parser(verb, ct)
        try:
            args = parser.parse_args(argv[1:])
        except _Exit as e:
            return e.status
        except _UsageError as e:
            sys.stderr.write(parser.format_usage())
            sys.stderr.write("dmt %s: error: %s\n" % (verb, e))
            return 3
        if verb == "plan" and args.preflight and args.offline:
            sys.stderr.write("--preflight needs a connection; it cannot be combined with --offline\n")
            return 3
        return _COMMANDS[verb](args, repo_root)
    except Exception as e:  # no exception escapes main
        return _handle(e)


def run_results(command, status, results, elapsed_seconds):
    return _run_results(command, status, results, elapsed_seconds, None)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _handle(exc):
    if _is(exc, "PlanError"):
        for message in _g(exc, "messages"):
            print(message, file=sys.stderr)
        return 1
    print("error: %s" % exc, file=sys.stderr)
    if _is(exc, "ConfigError", "SelectorError"):
        return 3
    if _is(exc, "ConnectionFailed"):
        return 4
    if _is(exc, "PolicyRefused", "LockHeld"):
        return 2
    return 1


def _run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _dep("manifest-types", "manifest_types", repo_root)
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
        f.write("\n")


def _write_rr(target_dir, command, status, results, start, repo_root):
    rr = _run_results(command, status, results, time.monotonic() - start, repo_root)
    _write_json(os.path.join(target_dir, "run_results.json"), rr)


def _setup(args, repo_root):
    ct = _dep("compile-task", "compile_task", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    if not _g(outcome, "ok"):
        ct.print_diagnostics(_g(outcome, "diagnostics"), sys.stderr)
        return ctx, None
    return ctx, _g(outcome, "manifest")


def _load_state(args, repo_root):
    if args.state:
        sc = _dep("state-compare", "state_compare", repo_root)
        return sc.load_state(args.state, repo_root=repo_root)
    return None


def _selection(manifest, args, state_manifest, repo_root):
    if args.select or args.exclude:
        se = _dep("selector-engine", "selector_engine", repo_root)
        return se.select(manifest, args.select, args.exclude, previous=state_manifest, repo_root=repo_root)
    return None


def _audit_schema(ctx):
    defaults = _g(_g(ctx, "project"), "defaults")
    return _g(defaults, "audit_schema") or _g(_g(ctx, "target"), "schema")


def _connect(ctx, repo_root):
    cn = _dep("connectors", "connectors", repo_root)
    return cn.connect(_g(ctx, "target"), repo_root=repo_root)


def _introspect(ctx, manifest, conn, repo_root):
    ci = _dep("catalog-introspector", "catalog_introspector", repo_root)
    return ci.introspect(
        conn,
        _g(ctx, "dialect"),
        ci.schemas_for(manifest, extra=[]),
        database=_g(_g(ctx, "target"), "database"),
        repo_root=repo_root,
    )


def _compute_plan(ctx, manifest, selected, args, state_manifest, conn, repo_root):
    mp = _dep("migration-planner", "migration_planner", repo_root)
    dialect = _g(ctx, "dialect")
    if conn is None:
        mt = _dep("manifest-types", "manifest_types", repo_root)
        catalog = mt.Manifest()
        previous = state_manifest
    else:
        catalog = _introspect(ctx, manifest, conn, repo_root)
        if args.state:
            previous = state_manifest
        else:
            de = _dep("deploy-executor", "deploy_executor", repo_root)
            previous = de.read_previous(
                conn,
                dialect,
                _audit_schema(ctx),
                _g(_g(ctx, "project"), "name"),
                _g(_g(ctx, "target"), "target_name"),
                repo_root=repo_root,
            )
    p = mp.plan(manifest, catalog, dialect, previous=previous, select=selected, repo_root=repo_root)
    return p, catalog


def _refusals(p, manifest, dialect, conn, repo_root):
    mt = _dep("manifest-types", "manifest_types", repo_root)
    nodes = _g(manifest, "nodes")
    steps = _g(p, "steps")
    renamed = {_g(s, "unique_id") for s in steps if _g(s, "kind") == "rename_table"}
    seen = set()
    has_rows = {}
    refusals = []
    for step in steps:
        uid = _g(step, "unique_id")
        for reason in _g(step, "reasons"):
            if _g(reason, "kind") != "add_column":
                continue
            if not _g(_g(reason, "detail"), "requires_empty_table"):
                continue
            column = _g(reason, "column")
            node = nodes[uid]
            if any(_g(c, "name") == column and _g(c, "identity") for c in _g(node, "columns")):
                continue
            if (uid, column) in seen:
                continue
            seen.add((uid, column))
            table_node = node
            if uid in renamed:
                table_node = dataclasses.replace(node, name=_g(node, "renamed_from"))
            rel = dialect.relation(table_node)
            if rel not in has_rows:
                rows = conn.query(dialect.limit_query("SELECT 1 AS dmt_row FROM " + rel, 1))
                has_rows[rel] = bool(rows)
            if has_rows[rel]:
                rk = mt.relation_key(node)
                refusals.append({
                    "code": "E501",
                    "relation_key": rk,
                    "column": column,
                    "path": _g(node, "original_file_path"),
                    "message": _E501_MESSAGE.format(rk=rk, col=column),
                })
    return refusals


def _print_refusals(refusals):
    for r in refusals:
        path = _g(r, "path")
        line = "error %s: %s" % (_g(r, "code"), _g(r, "message"))
        if path is not None:
            line = "%s: %s" % (path, line)
        print(line, file=sys.stderr)


def _preflight(p, manifest, catalog, dialect, conn, sample_size, repo_root):
    mt = _dep("manifest-types", "manifest_types", repo_root)
    it = _dep("integrity-tests", "integrity_tests", repo_root)
    nodes = _g(manifest, "nodes")
    enforcement = _g(p, "enforcement")
    catalog_keys = {mt.relation_key(n).lower() for n in _g(catalog, "nodes").values()}
    targets = set()
    for step in _g(p, "steps"):
        kind = _g(step, "kind")
        if kind not in ("add_constraint", "alter_column_nullable", "rebuild_table"):
            continue
        uid = _g(step, "unique_id")
        node = nodes[uid]
        if mt.relation_key(node).lower() not in catalog_keys:
            continue
        modes = enforcement[uid]
        if kind == "add_constraint":
            for reason in _g(step, "reasons"):
                name = _g(reason, "constraint")
                if modes.get(name) == "native":
                    targets.add((uid, name))
        elif kind == "alter_column_nullable":
            for reason in _g(step, "reasons"):
                if _g(_g(reason, "detail"), "nullable") is False:
                    targets.add((uid, _g(reason, "column")))
        else:
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name))
            for column in _g(node, "columns"):
                if not _g(column, "nullable"):
                    targets.add((uid, _g(column, "name")))
    entities = sorted({uid for uid, _ in targets})
    tests = [
        t for t in it.build_tests(
            manifest, enforcement, dialect, select=entities, include_native=True, repo_root=repo_root
        )
        if (_g(t, "unique_id"), _g(t, "constraint")) in targets
    ]
    run = it.run_tests(tests, conn, dialect, sample_size=sample_size)
    results = _g(run, "results")
    violated = 0
    for r in results:
        status = _g(r, "status")
        rk = mt.relation_key(nodes[_g(r, "unique_id")])
        constraint = _g(r, "constraint")
        if status == "fail":
            violated += 1
            print("Preflight: %s existing rows violate %s on %s" % (_g(r, "failures"), constraint, rk))
            for row in _g(r, "sample"):
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print("Preflight: could not check %s on %s: %s" % (constraint, rk, _g(r, "message")))
    print("Preflight: %d constraint(s) checked, %d violated" % (len(results), violated))
    return violated > 0


def _modes(manifest, dialect, selected, repo_root):
    dc = _dep("dialect-core", "dialect_core", repo_root)
    caps = _g(dialect, "capabilities")
    nodes = _g(manifest, "nodes")
    uids = selected if selected is not None else list(nodes)
    modes = {}
    for uid in uids:
        node = nodes[uid]
        if _g(node, "resource_type") == "entity":
            modes[uid] = _g(dc.resolve_enforcement(node, caps, strict=False), "modes")
    return modes


def _group_status(statuses):
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _step_dict(r):
    return {
        "index": _g(r, "index"),
        "kind": _g(r, "kind"),
        "unique_id": _g(r, "unique_id"),
        "status": _g(r, "status"),
        "message": _g(r, "message"),
        "duration_ms": _g(r, "duration_ms"),
        "sql": _g(r, "sql"),
    }


def _is_secret(key):
    lowered = key.lower()
    return any(part in lowered for part in _SECRET_PARTS)


def _profiles_dir(args, project_dir):
    given = getattr(args, "profiles_dir", None)
    if given:
        return os.path.abspath(given)
    for d in (
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        os.path.expanduser("~/.dmt"),
        os.path.expanduser("~/.dbt"),
    ):
        if d and os.path.isfile(os.path.join(d, "profiles.yml")):
            return os.path.abspath(d)
    return None


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_debug(args, repo_root):
    ct = _dep("compile-task", "compile_task", repo_root)
    mt = _dep("manifest-types", "manifest_types", repo_root)
    cn = _dep("connectors", "connectors", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    project = _g(ctx, "project")
    target = _g(ctx, "target")
    project_dir = _g(ctx, "project_dir")
    print("dmt version: %s" % mt.dmt_version())
    print("project: %s" % _g(project, "name"))
    print("project directory: %s" % project_dir)
    print("profiles directory: %s" % _profiles_dir(args, project_dir))
    print("profile: %s" % _g(target, "profile_name"))
    print("target: %s" % _g(target, "target_name"))
    print("  type: %s" % _g(target, "type"))
    print("  schema: %s" % _g(target, "schema"))
    print("  database: %s" % _g(target, "database"))
    print("  credentials:")
    for key, value in _g(target, "credentials").items():
        print("    %s: %s" % (key, "***" if _is_secret(key) else value))
    sql = "SELECT 1 FROM DUAL" if _g(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = cn.connect(target, repo_root=repo_root)
        conn.query(sql)
    except Exception as e:
        print("Connection test: FAILED %s" % e)
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _show_plan(p, target_dir, repo_root):
    mp = _dep("migration-planner", "migration_planner", repo_root)
    os.makedirs(target_dir, exist_ok=True)
    mp.write_plan(p, target_dir)
    sql = mp.render_sql(p)
    if sql:
        print(sql.rstrip("\n"))
    for warning in _g(p, "warnings"):
        print("Warning: %s" % warning)
    if _g(p, "steps"):
        s = _g(p, "summary")
        print("Plan: %s to add, %s safe, %s destructive"
              % (_g(s, "additive"), _g(s, "safe"), _g(s, "destructive")))
    else:
        print("No changes.")


def _cmd_plan(args, repo_root):
    ctx, manifest = _setup(args, repo_root)
    if manifest is None:
        return 1
    target_dir = _g(ctx, "target_dir")
    state = _load_state(args, repo_root)
    selected = _selection(manifest, args, state, repo_root)
    detailed = 2 if args.detailed_exitcode else 0
    if args.offline:
        p, _ = _compute_plan(ctx, manifest, selected, args, state, None, repo_root)
        _show_plan(p, target_dir, repo_root)
        return detailed if _g(p, "steps") else 0
    conn = _connect(ctx, repo_root)
    try:
        p, catalog = _compute_plan(ctx, manifest, selected, args, state, conn, repo_root)
        refusals = _refusals(p, manifest, _g(ctx, "dialect"), conn, repo_root)
        if refusals:
            mt = _dep("manifest-types", "manifest_types", repo_root)
            _print_refusals(refusals)
            sql_path = os.path.join(target_dir, "plan.sql")
            if os.path.exists(sql_path):
                os.remove(sql_path)
            _write_json(os.path.join(target_dir, "plan.json"), {
                "metadata": mt.new_metadata(),
                "project_name": _g(p, "project_name"),
                "target_name": _g(p, "target_name"),
                "adapter_type": _g(p, "adapter_type"),
                "refusals": refusals,
            })
            return 2
        _show_plan(p, target_dir, repo_root)
        if args.preflight and _preflight(
            p, manifest, catalog, _g(ctx, "dialect"), conn, args.sample_size or 5, repo_root
        ):
            return 1
    finally:
        conn.close()
    return detailed if _g(p, "steps") else 0


def _cmd_apply(args, repo_root):
    start = time.monotonic()
    ctx, manifest = _setup(args, repo_root)
    if manifest is None:
        return 1
    mp = _dep("migration-planner", "migration_planner", repo_root)
    de = _dep("deploy-executor", "deploy_executor", repo_root)
    target_dir = _g(ctx, "target_dir")
    dialect = _g(ctx, "dialect")
    project = _g(ctx, "project")

    saved = None
    if args.plan:
        with open(args.plan, encoding="utf-8") as f:
            saved_data = json.load(f)
        if saved_data.get("refusals"):
            _print_refusals(saved_data["refusals"])
            _write_rr(target_dir, "apply", "refused", [], start, repo_root)
            return 2
        saved = mp.read_plan(args.plan)

    state = _load_state(args, repo_root)
    selected = _selection(manifest, args, state, repo_root)
    conn = _connect(ctx, repo_root)
    try:
        p, catalog = _compute_plan(ctx, manifest, selected, args, state, conn, repo_root)
        refusals = _refusals(p, manifest, dialect, conn, repo_root)
        if refusals:
            _print_refusals(refusals)
            _write_rr(target_dir, "apply", "refused", [], start, repo_root)
            return 2
        if saved is not None:
            saved_sql = [_g(s, "sql") for s in _g(saved, "steps")]
            fresh_sql = [_g(s, "sql") for s in _g(p, "steps")]
            if saved_sql != fresh_sql:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                _write_rr(target_dir, "apply", "refused", [], start, repo_root)
                return 2
            p = saved
        if args.preflight and _preflight(
            p, manifest, catalog, dialect, conn, args.sample_size or 5, repo_root
        ):
            print("Apply refused: existing rows violate constraints the plan would enforce",
                  file=sys.stderr)
            _write_rr(target_dir, "apply", "refused", [], start, repo_root)
            return 2
        try:
            result = de.apply(
                p,
                conn,
                dialect,
                manifest=manifest,
                audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_g(project, "on_apply_start"),
                hooks_end=_g(project, "on_apply_end"),
                break_lock=args.break_lock,
                repo_root=repo_root,
            )
        except Exception as e:
            if _is(e, "PolicyRefused", "LockHeld"):
                _write_rr(target_dir, "apply", "refused", [], start, repo_root)
            raise

        step_results = _g(result, "steps")
        status = _g(result, "status")
        results = [_step_dict(r) for r in step_results]
        by_index = {_g(r, "index"): _g(r, "status") for r in step_results}
        groups = mp.group_steps(_g(p, "steps"))
        group_statuses = []
        for g in groups:
            gs = _group_status([by_index.get(_g(s, "index")) for s in _g(g, "steps")])
            group_statuses.append(gs)
            print("%s %s %s" % (_g(g, "label"), gs, _g(g, "description")))

        if status == "error":
            for r in step_results:
                if _g(r, "status") == "error":
                    print("Apply failed at step %s: %s" % (_g(r, "index"), _g(r, "message")))
                    break
            _write_rr(target_dir, "apply", "error", results, start, repo_root)
            return 1
        if status == "partial":
            validate = [
                gs for g, gs in zip(groups, group_statuses)
                if _g(_g(g, "steps")[0], "phase") == "validate"
            ]
            failed = sum(1 for gs in validate if gs != "success")
            print("Apply partly complete: %d of %d constraint validation(s) failed; "
                  "those constraints are in place but existing rows were not checked"
                  % (failed, len(validate)))
            _write_rr(target_dir, "apply", "partial", results, start, repo_root)
            return 1

        print("Apply complete: %d change(s)" % len(groups))
        if _g(p, "steps") and not args.skip_convergence_check:
            catalog2 = _introspect(ctx, manifest, conn, repo_root)
            fresh = mp.plan(manifest, catalog2, dialect, previous=manifest, select=selected,
                            repo_root=repo_root)
            fresh_groups = mp.group_steps(_g(fresh, "steps"))
            if fresh_groups:
                print("Apply did not converge: a fresh plan still has %d change(s):"
                      % len(fresh_groups))
                for g in fresh_groups:
                    print("  %s %s" % (_g(g, "label"), _g(g, "description")))
                _write_rr(target_dir, "apply", "not_converged", results, start, repo_root)
                return 1
            print("Converged: a fresh plan has no changes.")
        _write_rr(target_dir, "apply", "success", results, start, repo_root)
        return 0
    finally:
        conn.close()


def _cmd_test(args, repo_root):
    start = time.monotonic()
    ctx, manifest = _setup(args, repo_root)
    if manifest is None:
        return 1
    dialect = _g(ctx, "dialect")
    target_dir = _g(ctx, "target_dir")
    selected = _selection(manifest, args, None, repo_root)
    modes = _modes(manifest, dialect, selected, repo_root)
    if args.fixtures:
        return _run_fixtures(ctx, manifest, modes, selected, start, repo_root)
    it = _dep("integrity-tests", "integrity_tests", repo_root)
    tests = it.build_tests(manifest, modes, dialect, select=selected, include_native=args.all,
                           repo_root=repo_root)
    conn = _connect(ctx, repo_root)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    for r in _g(run, "results"):
        status = _g(r, "status")
        if status == "pass":
            print("PASS %s" % _g(r, "name"))
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (_g(r, "name"), _g(r, "failures")))
        else:
            print("ERROR %s: %s" % (_g(r, "name"), _g(r, "message")))
    summary = _g(run, "summary")
    print("Tests: %s passed, %s failed, %s errored"
          % (_g(summary, "pass"), _g(summary, "fail"), _g(summary, "error")))
    run_status = _g(run, "status")
    _write_rr(target_dir, "test", run_status, [_as_dict(r) for r in _g(run, "results")],
              start, repo_root)
    return 1 if run_status == "fail" else 0


def _run_fixtures(ctx, manifest, modes, selected, start, repo_root):
    cf = _dep("constraint-fixtures", "constraint_fixtures", repo_root)
    project = _g(ctx, "project")
    try:
        fixtures = cf.load_fixtures(_g(ctx, "project_dir"), _g(project, "fixture_paths"), manifest)
    except cf.FixtureError as e:
        for message in _g(e, "messages"):
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _connect(ctx, repo_root)
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, _g(ctx, "dialect"),
                              select=selected, repo_root=repo_root)
    finally:
        conn.close()
    for r in _g(run, "results"):
        status = _g(r, "status")
        if status == "pass":
            print("PASS %s (%s)" % (_g(r, "name"), _g(r, "message")))
        elif status == "fail":
            print("FAIL %s: %s" % (_g(r, "name"), _g(r, "message")))
        else:
            print("ERROR %s: %s" % (_g(r, "name"), _g(r, "message")))
    summary = _g(run, "summary")
    print("Fixtures: %s passed, %s failed, %s errored"
          % (_g(summary, "pass"), _g(summary, "fail"), _g(summary, "error")))
    run_status = _g(run, "status")
    _write_rr(_g(ctx, "target_dir"), "test", run_status,
              [_as_dict(r) for r in _g(run, "results")], start, repo_root)
    return 1 if run_status == "fail" else 0


def _cmd_unlock(args, repo_root):
    ct = _dep("compile-task", "compile_task", repo_root)
    de = _dep("deploy-executor", "deploy_executor", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    conn = _connect(ctx, repo_root)
    try:
        n = de.release_lock(
            conn,
            _g(ctx, "dialect"),
            _audit_schema(ctx),
            _g(_g(ctx, "project"), "name"),
            _g(_g(ctx, "target"), "target_name"),
            repo_root=repo_root,
        )
    finally:
        conn.close()
    print("Released %s lock(s)" % n)
    return 0


_COMMANDS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}
