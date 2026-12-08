"""dmt verbs that touch a warehouse: debug, plan, apply, test, unlock."""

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
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, name, repo_root):
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, name + ".py")
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Deps:
    def __init__(self, repo_root):
        self.repo_root = repo_root

    def __getattr__(self, name):
        if name not in _SLUGS:
            raise AttributeError(name)
        module = _load(_SLUGS[name], name, self.repo_root)
        setattr(self, name, module)
        return module


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


# ---------------------------------------------------------------------------
# Run results
# ---------------------------------------------------------------------------

def _run_results(mt, command, status, results, elapsed_seconds):
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def run_results(command, status, results, elapsed_seconds):
    mt = _load("manifest-types", "manifest_types", None)
    return _run_results(mt, command, status, results, elapsed_seconds)


def _write_run_results(d, ctx, command, status, results, start):
    data = _run_results(d.manifest_types, command, status, results,
                        time.monotonic() - start)
    target_dir = _get(ctx, "target_dir")
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w",
              encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, default=str)
        handle.write("\n")


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _UsageError(Exception):
    pass


class _HelpExit(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _HelpExit(status)


_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % text)
    return value


def _add_selection(parser, state=True):
    parser.add_argument(
        "--select", "-s", dest="select", nargs="+", action="extend",
        metavar="S",
        help="Include the entities these selectors match (repeatable)")
    parser.add_argument(
        "--exclude", dest="exclude", nargs="+", action="extend", metavar="S",
        help="Leave out the entities these selectors match (repeatable)")
    if state:
        parser.add_argument(
            "--state", dest="state", metavar="DIR",
            help="Read the previous manifest from DIR/manifest.json instead of the audit table")


def _add_sample_size(parser):
    parser.add_argument(
        "--sample-size", dest="sample_size", type=_positive_int, metavar="N",
        help="Violating rows to report per failing test (default: 5)")


def _add_preflight(parser):
    parser.add_argument(
        "--preflight", dest="preflight", action="store_true",
        help="Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do")


def _build_parser(verb, ct):
    parser = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(parser)
    if verb == "plan":
        _add_selection(parser)
        parser.add_argument(
            "--offline", dest="offline", action="store_true",
            help="Plan against an empty catalog without connecting")
        parser.add_argument(
            "--detailed-exitcode", dest="detailed_exitcode", action="store_true",
            help="Exit 2 when the plan has changes and 0 when it has none (1 still means an error)")
        _add_preflight(parser)
        _add_sample_size(parser)
    elif verb == "apply":
        _add_selection(parser)
        parser.add_argument(
            "--allow-destructive", dest="allow_destructive", action="store_true",
            help="Allow steps that drop or rebuild objects or narrow types")
        parser.add_argument(
            "--plan", dest="plan", metavar="FILE",
            help="Apply this saved plan.json, refused when it is stale")
        parser.add_argument(
            "--break-lock", dest="break_lock", action="store_true",
            help="Release a stale deploy lock before applying")
        _add_preflight(parser)
        _add_sample_size(parser)
        parser.add_argument(
            "--skip-convergence-check", dest="skip_convergence_check",
            action="store_true",
            help="Do not re-plan after a successful apply to confirm nothing is left to change")
    elif verb == "test":
        _add_selection(parser, state=False)
        parser.add_argument(
            "--all", dest="all", action="store_true",
            help="Also test constraints the target enforces natively, and NOT NULL columns")
        _add_sample_size(parser)
        parser.add_argument(
            "--fixtures", dest="fixtures", action="store_true",
            help="Run the project's constraint fixtures instead of the integrity tests")
    return parser


def _exit_code(exc):
    names = {cls.__name__ for cls in type(exc).__mro__}
    if names & {"ConfigError", "SelectorError"}:
        return 3
    if "ConnectionFailed" in names:
        return 4
    if names & {"PolicyRefused", "LockHeld"}:
        return 2
    return 1


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _compile(d, ctx):
    outcome = d.compile_task.compile_context(ctx, repo_root=d.repo_root)
    if not _get(outcome, "ok"):
        d.compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
        return None
    return _get(outcome, "manifest")


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _connect(d, ctx):
    return d.connectors.connect(_get(ctx, "target"), repo_root=d.repo_root)


def _selection(d, args, manifest, state):
    select = getattr(args, "select", None)
    exclude = getattr(args, "exclude", None)
    if not select and not exclude:
        return None
    return d.selector_engine.select(manifest, select, exclude, previous=state,
                                    repo_root=d.repo_root)


def _catalog(d, ctx, manifest, conn, offline):
    if offline:
        return d.manifest_types.Manifest()
    ci = d.catalog_introspector
    schemas = ci.schemas_for(manifest, extra=[])
    return ci.introspect(conn, _get(ctx, "dialect"), schemas,
                         database=_get(_get(ctx, "target"), "database"),
                         repo_root=d.repo_root)


def _make_plan(d, ctx, args, manifest, conn, offline):
    state_dir = getattr(args, "state", None)
    state = None
    if state_dir:
        state = d.state_compare.load_state(state_dir, repo_root=d.repo_root)
    selection = _selection(d, args, manifest, state)
    catalog = _catalog(d, ctx, manifest, conn, offline)
    previous = state
    if not state_dir and not offline:
        previous = d.deploy_executor.read_previous(
            conn, _get(ctx, "dialect"), _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"),
            _get(_get(ctx, "target"), "target_name"),
            repo_root=d.repo_root)
    p = d.migration_planner.plan(manifest, catalog, _get(ctx, "dialect"),
                                 previous=previous, select=selection,
                                 repo_root=d.repo_root)
    return p, catalog, selection


def _print_plan_error(exc):
    for message in getattr(exc, "messages"):
        sys.stderr.write("%s\n" % message)


def _print_plan(d, p):
    steps = _get(p, "steps") or []
    if steps:
        text = d.migration_planner.render_sql(p)
        print(text.rstrip("\n"))
        summary = _get(p, "summary") or {}
        print("Plan: %s to add, %s safe, %s destructive" % (
            _get(summary, "additive"), _get(summary, "safe"),
            _get(summary, "destructive")))
    else:
        print("No changes.")


def _preflight(d, ctx, args, manifest, p, catalog, conn):
    mt = d.manifest_types
    dialect = _get(ctx, "dialect")
    nodes = _get(manifest, "nodes") or {}
    enforcement = _get(p, "enforcement") or {}
    catalog_keys = {mt.relation_key(n).lower()
                    for n in (_get(catalog, "nodes") or {}).values()}
    targets = set()
    for step in _get(p, "steps") or []:
        uid = _get(step, "unique_id")
        node = nodes.get(uid)
        if node is None or mt.relation_key(node).lower() not in catalog_keys:
            continue
        modes = _get(enforcement, uid) or {}
        kind = _get(step, "kind")
        reasons = _get(step, "reasons") or []
        if kind == "add_constraint":
            for reason in reasons:
                name = _get(reason, "constraint")
                if _get(modes, name) == "native":
                    targets.add((uid, name))
        elif kind == "alter_column_nullable":
            for reason in reasons:
                if _get(_get(reason, "detail") or {}, "nullable") is False:
                    targets.add((uid, _get(reason, "column")))
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name))
            for column in _get(node, "columns") or []:
                if not _get(column, "nullable"):
                    targets.add((uid, _get(column, "name")))
    entities = sorted({uid for uid, _ in targets})
    it = d.integrity_tests
    tests = it.build_tests(manifest, enforcement, dialect, select=entities,
                           include_native=True, repo_root=d.repo_root)
    chosen = [t for t in tests
              if (_get(t, "unique_id"), _get(t, "constraint")) in targets]
    run = it.run_tests(chosen, conn, dialect,
                       sample_size=getattr(args, "sample_size", None) or 5)
    results = _get(run, "results") or []
    violated = 0
    for result in results:
        status = _get(result, "status")
        rel = mt.relation_key(nodes[_get(result, "unique_id")])
        constraint = _get(result, "constraint")
        if status == "fail":
            violated += 1
            print("Preflight: %s existing rows violate %s on %s" % (
                _get(result, "failures"), constraint, rel))
            for row in _get(result, "sample") or []:
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print("Preflight: could not check %s on %s: %s" % (
                constraint, rel, _get(result, "message")))
    print("Preflight: %d constraint(s) checked, %d violated" % (len(results), violated))
    return violated > 0


def _step_dict(step):
    return {
        "index": _get(step, "index"),
        "kind": _get(step, "kind"),
        "unique_id": _get(step, "unique_id"),
        "status": _get(step, "status"),
        "message": _get(step, "message"),
        "duration_ms": _get(step, "duration_ms"),
        "sql": _get(step, "sql"),
    }


def _group_status(statuses):
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _resolve_modes(d, manifest, dialect, selection):
    caps = _get(dialect, "capabilities")
    modes = {}
    for uid, node in (_get(manifest, "nodes") or {}).items():
        if _get(node, "resource_type") == "entity" and (
                selection is None or uid in selection):
            resolved = d.dialect_core.resolve_enforcement(node, caps, strict=False)
            modes[uid] = _get(resolved, "modes")
    return modes


_SECRET_PARTS = ("password", "secret", "token", "passphrase")
_SECRET_KEYS = {"keyfile_json", "dsn", "private_key"}


def _is_secret(key):
    lower = str(key).lower()
    return lower in _SECRET_KEYS or any(part in lower for part in _SECRET_PARTS)


def _profiles_dir(args, project_dir):
    candidates = [
        getattr(args, "profiles_dir", None),
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        os.path.join(os.path.expanduser("~"), ".dmt"),
        os.path.join(os.path.expanduser("~"), ".dbt"),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return os.path.abspath(candidate)
    return None


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_debug(args, d):
    ctx = d.compile_task.build_context(args, repo_root=d.repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    print("dmt version: %s" % d.manifest_types.dmt_version())
    print("project: %s" % _get(project, "name"))
    print("project dir: %s" % _get(ctx, "project_dir"))
    print("profiles dir: %s" % _profiles_dir(args, _get(ctx, "project_dir")))
    print("profile: %s" % _get(target, "profile_name"))
    print("target: %s" % _get(target, "target_name"))
    print("type: %s" % _get(target, "type"))
    print("schema: %s" % _get(target, "schema"))
    print("database: %s" % _get(target, "database"))
    print("credentials:")
    for key, value in (_get(target, "credentials") or {}).items():
        print("  %s: %s" % (key, "***" if _is_secret(key) else value))
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    try:
        conn = _connect(d, ctx)
    except Exception as exc:
        print("Connection test: FAILED %s" % (getattr(exc, "message", None) or exc))
        return 4
    try:
        conn.query(sql)
    except Exception as exc:
        print("Connection test: FAILED %s" % (getattr(exc, "message", None) or exc))
        return 4
    finally:
        conn.close()
    print("Connection test: OK")
    return 0


def _cmd_plan(args, d):
    ctx = d.compile_task.build_context(args, repo_root=d.repo_root)
    manifest = _compile(d, ctx)
    if manifest is None:
        return 1
    offline = args.offline
    conn = None if offline else _connect(d, ctx)
    try:
        try:
            p, catalog, _ = _make_plan(d, ctx, args, manifest, conn, offline)
        except d.migration_planner.PlanError as exc:
            _print_plan_error(exc)
            return 1
        d.migration_planner.write_plan(p, _get(ctx, "target_dir"))
        _print_plan(d, p)
        if args.preflight and _preflight(d, ctx, args, manifest, p, catalog, conn):
            return 1
        if args.detailed_exitcode and _get(p, "steps"):
            return 2
        return 0
    finally:
        if conn is not None:
            conn.close()


def _sqls(p):
    return [_get(step, "sql") for step in _get(p, "steps") or []]


def _cmd_apply(args, d):
    start = time.monotonic()
    ctx = d.compile_task.build_context(args, repo_root=d.repo_root)
    manifest = _compile(d, ctx)
    if manifest is None:
        return 1
    planner = d.migration_planner
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    conn = _connect(d, ctx)
    try:
        try:
            p, catalog, selection = _make_plan(d, ctx, args, manifest, conn, False)
        except planner.PlanError as exc:
            _print_plan_error(exc)
            return 1
        if args.plan:
            saved = planner.read_plan(args.plan)
            if _sqls(saved) != _sqls(p):
                sys.stderr.write("plan is stale: re-run dmt plan\n")
                _write_run_results(d, ctx, "apply", "refused", [], start)
                return 2
            p = saved
        if args.preflight and _preflight(d, ctx, args, manifest, p, catalog, conn):
            sys.stderr.write("Apply refused: existing rows violate constraints "
                             "the plan would enforce\n")
            _write_run_results(d, ctx, "apply", "refused", [], start)
            return 2
        try:
            result = d.deploy_executor.apply(
                p, conn, dialect, manifest=manifest,
                audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_get(project, "on_apply_start"),
                hooks_end=_get(project, "on_apply_end"),
                break_lock=args.break_lock, repo_root=d.repo_root)
        except Exception as exc:
            if _exit_code(exc) == 2:
                _write_run_results(d, ctx, "apply", "refused", [], start)
            raise
        step_results = _get(result, "steps") or []
        by_index = {_get(s, "index"): s for s in step_results}
        steps = _get(p, "steps") or []
        groups = planner.group_steps(steps)
        for group in groups:
            statuses = [_get(by_index.get(_get(st, "index")), "status")
                        for st in _get(group, "steps")]
            print("%s %s %s" % (_get(group, "label"), _group_status(statuses),
                                _get(group, "description")))
        results = [_step_dict(s) for s in step_results]
        if _get(result, "status") != "success":
            failed = next((s for s in step_results
                           if _get(s, "status") == "error"), None)
            print("Apply failed at step %s: %s" % (_get(failed, "index"),
                                                   _get(failed, "message")))
            _write_run_results(d, ctx, "apply", "error", results, start)
            return 1
        print("Apply complete: %d change(s)" % len(groups))
        status = "success"
        code = 0
        if steps and not args.skip_convergence_check:
            catalog2 = _catalog(d, ctx, manifest, conn, False)
            again = planner.plan(manifest, catalog2, dialect, previous=manifest,
                                 select=selection, repo_root=d.repo_root)
            again_steps = _get(again, "steps") or []
            if again_steps:
                again_groups = planner.group_steps(again_steps)
                print("Apply did not converge: a fresh plan still has %d change(s):"
                      % len(again_groups))
                for group in again_groups:
                    print("  %s %s" % (_get(group, "label"), _get(group, "description")))
                status = "not_converged"
                code = 1
            else:
                print("Converged: a fresh plan has no changes.")
        _write_run_results(d, ctx, "apply", status, results, start)
        return code
    finally:
        conn.close()


def _run_fixtures(d, ctx, manifest, modes, selection, start):
    cf = d.constraint_fixtures
    try:
        fixtures = cf.load_fixtures(_get(ctx, "project_dir"),
                                    _get(_get(ctx, "project"), "fixture_paths"),
                                    manifest)
    except cf.FixtureError as exc:
        for message in getattr(exc, "messages"):
            sys.stderr.write("%s\n" % message)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _connect(d, ctx)
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, _get(ctx, "dialect"),
                              select=selection, repo_root=d.repo_root)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for result in results:
        status = _get(result, "status")
        name = _get(result, "name")
        message = _get(result, "message")
        if status == "pass":
            print("PASS %s (%s)" % (name, message))
        elif status == "fail":
            print("FAIL %s: %s" % (name, message))
        else:
            print("ERROR %s: %s" % (name, message))
    summary = _get(run, "summary") or {}
    print("Fixtures: %s passed, %s failed, %s errored" % (
        _get(summary, "pass"), _get(summary, "fail"), _get(summary, "error")))
    run_status = _get(run, "status")
    _write_run_results(d, ctx, "test", run_status,
                       [_as_dict(r) for r in results], start)
    return 1 if run_status == "fail" else 0


def _cmd_test(args, d):
    start = time.monotonic()
    ctx = d.compile_task.build_context(args, repo_root=d.repo_root)
    manifest = _compile(d, ctx)
    if manifest is None:
        return 1
    dialect = _get(ctx, "dialect")
    selection = _selection(d, args, manifest, None)
    modes = _resolve_modes(d, manifest, dialect, selection)
    if args.fixtures:
        return _run_fixtures(d, ctx, manifest, modes, selection, start)
    it = d.integrity_tests
    tests = it.build_tests(manifest, modes, dialect, select=selection,
                           include_native=args.all, repo_root=d.repo_root)
    conn = _connect(d, ctx)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for result in results:
        status = _get(result, "status")
        name = _get(result, "name")
        if status == "pass":
            print("PASS %s" % name)
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (name, _get(result, "failures")))
        else:
            print("ERROR %s: %s" % (name, _get(result, "message")))
    summary = _get(run, "summary") or {}
    print("Tests: %s passed, %s failed, %s errored" % (
        _get(summary, "pass"), _get(summary, "fail"), _get(summary, "error")))
    run_status = _get(run, "status")
    _write_run_results(d, ctx, "test", run_status,
                       [_as_dict(r) for r in results], start)
    return 1 if run_status == "fail" else 0


def _cmd_unlock(args, d):
    ctx = d.compile_task.build_context(args, repo_root=d.repo_root)
    conn = _connect(d, ctx)
    try:
        count = d.deploy_executor.release_lock(
            conn, _get(ctx, "dialect"), _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"),
            _get(_get(ctx, "target"), "target_name"),
            repo_root=d.repo_root)
    finally:
        conn.close()
    print("Released %s lock(s)" % count)
    return 0


_COMMANDS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}


def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in _COMMANDS:
        sys.stderr.write(_USAGE)
        return 3
    verb = argv[0]
    d = _Deps(repo_root)
    try:
        parser = _build_parser(verb, d.compile_task)
        try:
            args = parser.parse_args(argv[1:])
        except _HelpExit:
            return 0
        except _UsageError as exc:
            parser.print_usage(sys.stderr)
            sys.stderr.write("%s: error: %s\n" % (parser.prog, exc))
            return 3
        if getattr(args, "preflight", False) and getattr(args, "offline", False):
            sys.stderr.write("--preflight needs a connection; it cannot be "
                             "combined with --offline\n")
            return 3
        return _COMMANDS[verb](args, d)
    except Exception as exc:
        sys.stderr.write("error: %s\n" % exc)
        return _exit_code(exc)
