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
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return ""
        d = parent


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not (base and os.path.isdir(base)):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) or ""
    if existing is not None and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Deps:
    """Lazily loads each dependency from the repo_root main was called with."""

    def __init__(self, repo_root):
        self.repo_root = repo_root

    def __getattr__(self, name):
        module = _load(_SLUGS[name], name, self.repo_root)
        setattr(self, name, module)
        return module


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_dict(value):
    if isinstance(value, dict):
        return dict(value)
    return dataclasses.asdict(value)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def positive_int(text):
    value = int(text)
    if value < 1:
        raise ValueError(text)
    return value


_OPTIONS = {
    "select": (("--select", "-s"), dict(
        nargs="+", action="extend", metavar="S",
        help="Include the entities these selectors match (repeatable)")),
    "exclude": (("--exclude",), dict(
        nargs="+", action="extend", metavar="S",
        help="Leave out the entities these selectors match (repeatable)")),
    "state": (("--state",), dict(
        metavar="DIR",
        help="Read the previous manifest from DIR/manifest.json instead of the audit table")),
    "offline": (("--offline",), dict(
        action="store_true",
        help="Plan against an empty catalog without connecting")),
    "detailed_exitcode": (("--detailed-exitcode",), dict(
        action="store_true",
        help="Exit 2 when the plan has changes and 0 when it has none (1 still means an error)")),
    "preflight": (("--preflight",), dict(
        action="store_true",
        help="Count existing rows that violate each constraint the plan would enforce, "
             "and stop before applying if any do")),
    "skip_convergence_check": (("--skip-convergence-check",), dict(
        action="store_true",
        help="Do not re-plan after a successful apply to confirm nothing is left to change")),
    "allow_destructive": (("--allow-destructive",), dict(
        action="store_true",
        help="Allow steps that drop or rebuild objects or narrow types")),
    "plan": (("--plan",), dict(
        metavar="FILE",
        help="Apply this saved plan.json, refused when it is stale")),
    "break_lock": (("--break-lock",), dict(
        action="store_true",
        help="Release a stale deploy lock before applying")),
    "all": (("--all",), dict(
        action="store_true",
        help="Also test constraints the target enforces natively, and NOT NULL columns")),
    "sample_size": (("--sample-size",), dict(
        type=positive_int, metavar="N",
        help="Violating rows to report per failing test (default: 5)")),
    "fixtures": (("--fixtures",), dict(
        action="store_true",
        help="Run the project's constraint fixtures instead of the integrity tests")),
}

_VERB_OPTIONS = {
    "debug": (),
    "plan": ("select", "exclude", "state", "offline", "detailed_exitcode",
             "preflight", "sample_size"),
    "apply": ("select", "exclude", "state", "allow_destructive", "plan",
              "break_lock", "preflight", "sample_size", "skip_convergence_check"),
    "test": ("select", "exclude", "all", "sample_size", "fixtures"),
    "unlock": (),
}


def _build_parser(deps):
    compile_task = deps.compile_task
    parser = argparse.ArgumentParser(prog="dmt", allow_abbrev=False)
    subparsers = parser.add_subparsers(dest="verb", metavar="VERB")
    subparsers.required = True
    for verb, options in _VERB_OPTIONS.items():
        sub = subparsers.add_parser(verb, allow_abbrev=False)
        compile_task.add_common_arguments(sub)
        for option in options:
            flags, kwargs = _OPTIONS[option]
            sub.add_argument(*flags, **kwargs)
    return parser


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_EXIT_CODES = {
    "ConfigError": 3,
    "SelectorError": 3,
    "ConnectionFailed": 4,
    "PolicyRefused": 2,
    "LockHeld": 2,
}

_SECRET_WORDS = ("password", "passphrase", "secret", "token", "keyfile_json", "dsn")

_PING = {"oracle": "SELECT 1 FROM DUAL"}


def _exit_code(exc):
    for cls in type(exc).__mro__:
        if cls.__name__ in _EXIT_CODES:
            return _EXIT_CODES[cls.__name__]
    return 1


def _compile(args, deps):
    compile_task = deps.compile_task
    ctx = compile_task.build_context(args, repo_root=deps.repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=deps.repo_root)
    if not _get(outcome, "ok"):
        compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
        return ctx, None
    return ctx, _get(outcome, "manifest")


def _load_state(args, deps):
    state_dir = getattr(args, "state", None)
    if state_dir:
        return deps.state_compare.load_state(state_dir, repo_root=deps.repo_root)
    return None


def _selection(args, manifest, state, deps):
    if args.select or args.exclude:
        return deps.selector_engine.select(
            manifest, args.select, args.exclude, previous=state, repo_root=deps.repo_root)
    return None


def _connect(deps, ctx):
    return deps.connectors.connect(_get(ctx, "target"), repo_root=deps.repo_root)


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _introspect(deps, ctx, manifest, conn):
    introspector = deps.catalog_introspector
    return introspector.introspect(
        conn, _get(ctx, "dialect"), introspector.schemas_for(manifest, extra=[]),
        database=_get(_get(ctx, "target"), "database"), repo_root=deps.repo_root)


def _empty_catalog(deps, ctx):
    types = deps.manifest_types
    target = _get(ctx, "target")
    return types.Manifest(
        metadata=types.new_metadata(), project_name=None,
        target_name=_get(target, "target_name"), adapter_type=_get(target, "type"))


def _read_previous(deps, ctx, conn):
    return deps.deploy_executor.read_previous(
        conn, _get(ctx, "dialect"), _audit_schema(ctx),
        _get(_get(ctx, "project"), "name"), _get(_get(ctx, "target"), "target_name"),
        repo_root=deps.repo_root)


def _plan(deps, ctx, manifest, catalog, previous, select):
    return deps.migration_planner.plan(
        manifest, catalog, _get(ctx, "dialect"), previous=previous, select=select,
        repo_root=deps.repo_root)


def _print_plan_error(exc):
    for message in _get(exc, "messages"):
        print(message, file=sys.stderr)


def _run_results(types, command, status, results, elapsed_seconds):
    return {
        "metadata": types.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def run_results(command, status, results, elapsed_seconds):
    types = _load("manifest-types", "manifest_types", None)
    return _run_results(types, command, status, results, elapsed_seconds)


def _write_run_results(deps, ctx, command, status, results, start):
    data = _run_results(deps.manifest_types, command, status, results,
                        time.monotonic() - start)
    target_dir = _get(ctx, "target_dir")
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
        fh.write("\n")


# ---------------------------------------------------------------------------
# Preflight (R-DTASK-011, R-DTASK-012)
# ---------------------------------------------------------------------------

def _preflight(deps, ctx, plan, manifest, catalog, conn, sample_size):
    types = deps.manifest_types
    tests_mod = deps.integrity_tests
    nodes = _get(manifest, "nodes")
    enforcement = _get(plan, "enforcement") or {}
    catalog_keys = {types.relation_key(n).lower()
                    for n in (_get(catalog, "nodes") or {}).values()}
    targets = set()
    entities = set()
    for step in _get(plan, "steps"):
        if (_get(step, "relation_key") or "").lower() not in catalog_keys:
            continue
        uid = _get(step, "unique_id")
        kind = _get(step, "kind")
        modes = enforcement.get(uid) or {}
        reasons = _get(step, "reasons") or []
        if kind == "add_constraint":
            for reason in reasons:
                name = _get(reason, "constraint")
                if name and modes.get(name) == "native":
                    targets.add((uid, name))
                    entities.add(uid)
        elif kind == "alter_column_nullable":
            for reason in reasons:
                if _get(_get(reason, "detail") or {}, "nullable") is False:
                    targets.add((uid, _get(reason, "column")))
                    entities.add(uid)
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name))
            for column in _get(nodes[uid], "columns") or []:
                if not _get(column, "nullable"):
                    targets.add((uid, _get(column, "name")))
            entities.add(uid)
    tests = tests_mod.build_tests(
        manifest, enforcement, _get(ctx, "dialect"), select=sorted(entities),
        include_native=True, repo_root=deps.repo_root)
    tests = [t for t in tests
             if (_get(t, "unique_id"), _get(t, "constraint")) in targets]
    run = tests_mod.run_tests(tests, conn, _get(ctx, "dialect"), sample_size=sample_size)
    violated = 0
    results = _get(run, "results")
    for result in results:
        uid = _get(result, "unique_id")
        key = types.relation_key(nodes[uid])
        constraint = _get(result, "constraint")
        status = _get(result, "status")
        if status == "fail":
            violated += 1
            print(f"Preflight: {_get(result, 'failures')} existing rows violate "
                  f"{constraint} on {key}")
            for row in _get(result, "sample") or []:
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print(f"Preflight: could not check {constraint} on {key}: "
                  f"{_get(result, 'message')}")
    print(f"Preflight: {len(results)} constraint(s) checked, {violated} violated")
    return violated > 0


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _profiles_dir(args, project_dir):
    given = getattr(args, "profiles_dir", None)
    if given:
        return os.path.abspath(given)
    candidates = [
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        os.path.expanduser("~/.dmt"),
        os.path.expanduser("~/.dbt"),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return os.path.abspath(candidate)
    return None


def _cmd_debug(args, deps):
    ctx = deps.compile_task.build_context(args, repo_root=deps.repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    project_dir = _get(ctx, "project_dir")
    print(f"dmt version: {deps.manifest_types.dmt_version()}")
    print(f"project: {_get(project, 'name')}")
    print(f"project directory: {project_dir}")
    print(f"profiles directory: {_profiles_dir(args, project_dir)}")
    print(f"profile: {_get(target, 'profile_name')}")
    print(f"target: {_get(target, 'target_name')}")
    print(f"type: {_get(target, 'type')}")
    print(f"schema: {_get(target, 'schema')}")
    print(f"database: {_get(target, 'database')}")
    print("credentials:")
    for key, value in (_get(target, "credentials") or {}).items():
        secret = any(word in str(key).lower() for word in _SECRET_WORDS)
        print(f"  {key}: {'***' if secret else value}")
    conn = None
    try:
        conn = _connect(deps, ctx)
        conn.query(_PING.get(_get(target, "type"), "SELECT 1"))
    except Exception as exc:  # the connection test reports every failure
        print(f"Connection test: FAILED {exc}")
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _cmd_plan(args, deps):
    planner = deps.migration_planner
    ctx, manifest = _compile(args, deps)
    if manifest is None:
        return 1
    state = _load_state(args, deps)
    select = _selection(args, manifest, state, deps)
    conn = None if args.offline else _connect(deps, ctx)
    try:
        if conn is None:
            catalog = _empty_catalog(deps, ctx)
            previous = state
        else:
            catalog = _introspect(deps, ctx, manifest, conn)
            previous = state if args.state else _read_previous(deps, ctx, conn)
        try:
            plan = _plan(deps, ctx, manifest, catalog, previous, select)
        except planner.PlanError as exc:
            _print_plan_error(exc)
            return 1
        planner.write_plan(plan, _get(ctx, "target_dir"))
        for line in planner.render_sql(plan).splitlines():
            print(line)
        for warning in _get(plan, "warnings") or []:
            print(f"Warning: {warning}")
        steps = _get(plan, "steps")
        summary = _get(plan, "summary")
        if steps:
            print(f"Plan: {_get(summary, 'additive')} to add, {_get(summary, 'safe')} safe, "
                  f"{_get(summary, 'destructive')} destructive")
        else:
            print("No changes.")
        if args.preflight and _preflight(deps, ctx, plan, manifest, catalog, conn,
                                         args.sample_size or 5):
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


def _cmd_apply(args, deps):
    start = time.monotonic()
    ctx, manifest = _compile(args, deps)
    if manifest is None:
        return 1
    state = _load_state(args, deps)
    select = _selection(args, manifest, state, deps)
    conn = _connect(deps, ctx)
    try:
        return _apply(args, deps, ctx, manifest, state, select, conn, start)
    finally:
        conn.close()


def _refuse(deps, ctx, message, start):
    print(message, file=sys.stderr)
    _write_run_results(deps, ctx, "apply", "refused", [], start)
    return 2


def _apply(args, deps, ctx, manifest, state, select, conn, start):
    planner = deps.migration_planner
    executor = deps.deploy_executor
    project = _get(ctx, "project")
    catalog = _introspect(deps, ctx, manifest, conn)
    previous = state if args.state else _read_previous(deps, ctx, conn)
    try:
        plan = _plan(deps, ctx, manifest, catalog, previous, select)
    except planner.PlanError as exc:
        _print_plan_error(exc)
        return 1
    if args.plan:
        saved = planner.read_plan(args.plan)
        saved_sql = [_get(s, "sql") for s in _get(saved, "steps")]
        fresh_sql = [_get(s, "sql") for s in _get(plan, "steps")]
        if saved_sql != fresh_sql:
            return _refuse(deps, ctx, "plan is stale: re-run dmt plan", start)
        plan = saved
    if args.preflight and _preflight(deps, ctx, plan, manifest, catalog, conn,
                                     args.sample_size or 5):
        return _refuse(deps, ctx, "Apply refused: existing rows violate constraints "
                                  "the plan would enforce", start)
    try:
        result = executor.apply(
            plan, conn, _get(ctx, "dialect"), manifest=manifest,
            audit_schema=_audit_schema(ctx), allow_destructive=args.allow_destructive,
            hooks_start=_get(project, "on_apply_start"),
            hooks_end=_get(project, "on_apply_end"),
            break_lock=args.break_lock, repo_root=deps.repo_root)
    except (executor.PolicyRefused, executor.LockHeld) as exc:
        return _refuse(deps, ctx, str(exc), start)

    step_results = list(_get(result, "steps") or [])
    by_index = {_get(s, "index"): s for s in step_results}
    steps = _get(plan, "steps")
    groups = planner.group_steps(steps)
    for group in groups:
        statuses = [_get(by_index.get(_get(s, "index")), "status")
                    for s in _get(group, "steps")]
        print(f"{_get(group, 'label')} {_group_status(statuses)} "
              f"{_get(group, 'description')}")
    status = _get(result, "status")
    code = 0
    if status == "success":
        print(f"Apply complete: {len(groups)} change(s)")
    else:
        failed = next((s for s in step_results if _get(s, "status") == "error"), None)
        print(f"Apply failed at step {_get(failed, 'index')}: {_get(failed, 'message')}")
        code = 1
    if status == "success" and steps and not args.skip_convergence_check:
        status, code = _converge(deps, ctx, manifest, select, conn)
    _write_run_results(deps, ctx, "apply", status,
                       [_step_dict(s) for s in step_results], start)
    return code


def _converge(deps, ctx, manifest, select, conn):
    catalog = _introspect(deps, ctx, manifest, conn)
    again = _plan(deps, ctx, manifest, catalog, manifest, select)
    steps = _get(again, "steps")
    if steps:
        groups = deps.migration_planner.group_steps(steps)
        print(f"Apply did not converge: a fresh plan still has {len(groups)} change(s):")
        for group in groups:
            print(f"  {_get(group, 'label')} {_get(group, 'description')}")
        return "not_converged", 1
    print("Converged: a fresh plan has no changes.")
    return "success", 0


def _resolve_modes(deps, ctx, manifest, select):
    resolve = deps.dialect_core.resolve_enforcement
    capabilities = _get(_get(ctx, "dialect"), "capabilities")
    return {
        uid: _get(resolve(node, capabilities, strict=False), "modes")
        for uid, node in _get(manifest, "nodes").items()
        if _get(node, "resource_type") == "entity" and (select is None or uid in select)
    }


def _cmd_test(args, deps):
    start = time.monotonic()
    ctx, manifest = _compile(args, deps)
    if manifest is None:
        return 1
    select = _selection(args, manifest, None, deps)
    modes = _resolve_modes(deps, ctx, manifest, select)
    if args.fixtures:
        return _fixtures(deps, ctx, manifest, modes, select, start)
    tests_mod = deps.integrity_tests
    dialect = _get(ctx, "dialect")
    conn = _connect(deps, ctx)
    try:
        tests = tests_mod.build_tests(manifest, modes, dialect, select=select,
                                      include_native=args.all, repo_root=deps.repo_root)
        run = tests_mod.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _get(run, "results")
    for result in results:
        name = _get(result, "name")
        status = _get(result, "status")
        if status == "pass":
            print(f"PASS {name}")
        elif status == "fail":
            print(f"FAIL {name} ({_get(result, 'failures')} violating rows)")
        else:
            print(f"ERROR {name}: {_get(result, 'message')}")
    summary = _get(run, "summary")
    print(f"Tests: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
          f"{_get(summary, 'error')} errored")
    status = _get(run, "status")
    _write_run_results(deps, ctx, "test", status, [_as_dict(r) for r in results], start)
    return 1 if status == "fail" else 0


def _fixtures(deps, ctx, manifest, modes, select, start):
    fixtures_mod = deps.constraint_fixtures
    project = _get(ctx, "project")
    try:
        fixtures = fixtures_mod.load_fixtures(
            _get(ctx, "project_dir"), _get(project, "fixture_paths"), manifest)
    except fixtures_mod.FixtureError as exc:
        for message in _get(exc, "messages"):
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _connect(deps, ctx)
    try:
        run = fixtures_mod.run_fixtures(fixtures, manifest, modes, conn,
                                        _get(ctx, "dialect"), select=select,
                                        repo_root=deps.repo_root)
    finally:
        conn.close()
    results = _get(run, "results")
    for result in results:
        name = _get(result, "name")
        message = _get(result, "message")
        status = _get(result, "status")
        if status == "pass":
            print(f"PASS {name} ({message})")
        elif status == "fail":
            print(f"FAIL {name}: {message}")
        else:
            print(f"ERROR {name}: {message}")
    summary = _get(run, "summary")
    print(f"Fixtures: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
          f"{_get(summary, 'error')} errored")
    status = _get(run, "status")
    _write_run_results(deps, ctx, "test", status, [_as_dict(r) for r in results], start)
    return 1 if status == "fail" else 0


def _cmd_unlock(args, deps):
    ctx = deps.compile_task.build_context(args, repo_root=deps.repo_root)
    conn = _connect(deps, ctx)
    try:
        count = deps.deploy_executor.release_lock(
            conn, _get(ctx, "dialect"), _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"), _get(_get(ctx, "target"), "target_name"),
            repo_root=deps.repo_root)
    finally:
        conn.close()
    print(f"Released {count} lock(s)")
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

def main(argv, *, repo_root=None):
    deps = _Deps(repo_root)
    try:
        try:
            args = _build_parser(deps).parse_args(list(argv))
        except SystemExit as exc:
            return 3 if exc.code else 0
        if getattr(args, "preflight", False) and getattr(args, "offline", False):
            print("--preflight needs a connection; it cannot be combined with --offline",
                  file=sys.stderr)
            return 3
        return _VERBS[args.verb](args, deps)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return _exit_code(exc)
