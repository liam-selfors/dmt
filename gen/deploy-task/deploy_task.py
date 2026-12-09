"""Deploy task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import re
import sys
import time


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _dep(module_name, repo_root):
    slug = module_name.replace("_", "-")
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    if path.endswith("__init__.py"):
        spec = importlib.util.spec_from_file_location(
            module_name, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


def _named(exc, *names):
    return any(cls.__name__ in names for cls in type(exc).__mro__)


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------

_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"

_HELP = {
    "select": "Include the entities these selectors match (repeatable)",
    "exclude": "Leave out the entities these selectors match (repeatable)",
    "state": "Read the previous manifest from DIR/manifest.json instead of the audit table",
    "offline": "Plan against an empty catalog without connecting",
    "detailed-exitcode": "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)",
    "preflight": "Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do",
    "skip-convergence-check": "Do not re-plan after a successful apply to confirm nothing is left to change",
    "allow-destructive": "Allow steps that drop or rebuild objects or narrow types",
    "plan": "Apply this saved plan.json, refused when it is stale",
    "break-lock": "Release a stale deploy lock before applying",
    "all": "Also test constraints the target enforces natively, and NOT NULL columns",
    "sample-size": "Violating rows to report per failing test (default: 5)",
    "fixtures": "Run the project's constraint fixtures instead of the integrity tests",
}


def _positive_int(text):
    value = int(text) if re.fullmatch(r"\d+", text) else 0
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return value


def _build_parser(verb, compile_task):
    parser = argparse.ArgumentParser(prog="dmt " + verb, allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    if verb in ("plan", "apply", "test"):
        parser.add_argument("--select", "-s", nargs="+", action="extend", metavar="S",
                            help=_HELP["select"])
        parser.add_argument("--exclude", nargs="+", action="extend", metavar="S",
                            help=_HELP["exclude"])
    if verb in ("plan", "apply"):
        parser.add_argument("--state", metavar="DIR", help=_HELP["state"])
    if verb == "plan":
        parser.add_argument("--offline", action="store_true", help=_HELP["offline"])
        parser.add_argument("--detailed-exitcode", action="store_true",
                            help=_HELP["detailed-exitcode"])
    if verb == "apply":
        parser.add_argument("--allow-destructive", action="store_true",
                            help=_HELP["allow-destructive"])
        parser.add_argument("--plan", metavar="FILE", help=_HELP["plan"])
        parser.add_argument("--break-lock", action="store_true", help=_HELP["break-lock"])
        parser.add_argument("--skip-convergence-check", action="store_true",
                            help=_HELP["skip-convergence-check"])
    if verb in ("plan", "apply"):
        parser.add_argument("--preflight", action="store_true", help=_HELP["preflight"])
    if verb == "test":
        parser.add_argument("--all", action="store_true", help=_HELP["all"])
        parser.add_argument("--fixtures", action="store_true", help=_HELP["fixtures"])
    if verb in ("plan", "apply", "test"):
        parser.add_argument("--sample-size", type=_positive_int, metavar="N",
                            help=_HELP["sample-size"])
    return parser


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def run_results(command, status, results, elapsed_seconds):
    manifest_types = _dep("manifest_types", None)
    return {
        "metadata": manifest_types.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def _write_run_results(target_dir, data):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, default=str)
        handle.write("\n")


def _setup(args, repo_root):
    compile_task = _dep("compile_task", repo_root)
    ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    return compile_task, ctx


def _compile(compile_task, ctx, repo_root):
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    if not _get(outcome, "ok"):
        compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
        return None
    return _get(outcome, "manifest")


def _selection(args, manifest, repo_root):
    select = args.select
    exclude = args.exclude
    if not (select or exclude):
        return None
    state_dir = getattr(args, "state", None)
    previous = None
    if state_dir:
        previous = _dep("state_compare", repo_root).load_state(state_dir, repo_root=repo_root)
    selector_engine = _dep("selector_engine", repo_root)
    return list(selector_engine.select(manifest, select, exclude, previous=previous,
                                       repo_root=repo_root))


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _connect(ctx, repo_root):
    return _dep("connectors", repo_root).connect(_get(ctx, "target"), repo_root=repo_root)


def _introspect(ctx, manifest, conn, repo_root):
    introspector = _dep("catalog_introspector", repo_root)
    return introspector.introspect(
        conn, _get(ctx, "dialect"), introspector.schemas_for(manifest, extra=[]),
        database=_get(_get(ctx, "target"), "database"), repo_root=repo_root)


def _build_plan(args, ctx, manifest, selected, conn, repo_root):
    planner = _dep("migration_planner", repo_root)
    manifest_types = _dep("manifest_types", repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    if conn is None:
        catalog = manifest_types.Manifest(metadata=manifest_types.new_metadata(),
                                          adapter_type=_get(target, "type"))
    else:
        catalog = _introspect(ctx, manifest, conn, repo_root)
    if args.state:
        previous = _dep("state_compare", repo_root).load_state(args.state, repo_root=repo_root)
    elif conn is not None:
        previous = _dep("deploy_executor", repo_root).read_previous(
            conn, dialect, _audit_schema(ctx), _get(_get(ctx, "project"), "name"),
            _get(target, "target_name"), repo_root=repo_root)
    else:
        previous = None
    result = planner.plan(manifest, catalog, dialect, previous=previous, select=selected,
                          repo_root=repo_root)
    return result, catalog


def _print_messages(exc, stream):
    for message in _get(exc, "messages") or []:
        print(message, file=stream)


def _modes(manifest, selected, dialect, repo_root):
    dialect_core = _dep("dialect_core", repo_root)
    chosen = None if selected is None else set(selected)
    modes = {}
    for uid, node in (_get(manifest, "nodes") or {}).items():
        if _get(node, "resource_type") == "entity" and (chosen is None or uid in chosen):
            resolved = dialect_core.resolve_enforcement(
                node, _get(dialect, "capabilities"), strict=False)
            modes[uid] = _get(resolved, "modes")
    return modes


# ---------------------------------------------------------------------------
# Preflight
# ---------------------------------------------------------------------------

def _preflight(plan, manifest, catalog, dialect, conn, sample_size, repo_root):
    manifest_types = _dep("manifest_types", repo_root)
    integrity = _dep("integrity_tests", repo_root)
    enforcement = _get(plan, "enforcement") or {}
    nodes = _get(manifest, "nodes") or {}
    targets = set()
    for step in _get(plan, "steps") or []:
        kind = _get(step, "kind")
        uid = _get(step, "unique_id")
        modes = _get(enforcement, uid) or {}
        if kind == "add_constraint":
            for reason in _get(step, "reasons") or []:
                name = _get(reason, "constraint")
                if _get(modes, name) == "native":
                    targets.add((uid, name, False))
        elif kind == "alter_column_nullable":
            for reason in _get(step, "reasons") or []:
                if _get(_get(reason, "detail") or {}, "nullable") is False:
                    targets.add((uid, _get(reason, "column"), True))
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name, False))
            for column in _get(nodes[uid], "columns") or []:
                if not _get(column, "nullable", True):
                    targets.add((uid, _get(column, "name"), True))
    tables = {manifest_types.relation_key(node).lower()
              for node in (_get(catalog, "nodes") or {}).values()}
    entities = sorted({uid for uid, _, _ in targets
                       if manifest_types.relation_key(nodes[uid]).lower() in tables})
    results = []
    if entities:
        tests = integrity.build_tests(manifest, enforcement, dialect, select=entities,
                                      include_native=True, repo_root=repo_root)
        chosen = [test for test in tests
                  if (_get(test, "unique_id"), _get(test, "constraint"),
                      _get(test, "kind") == "not_null") in targets]
        run = integrity.run_tests(chosen, conn, dialect, sample_size=sample_size or 5)
        results = _get(run, "results") or []
    violated = 0
    for result in results:
        relation = manifest_types.relation_key(nodes[_get(result, "unique_id")])
        constraint = _get(result, "constraint")
        status = _get(result, "status")
        if status == "fail":
            violated += 1
            print(f"Preflight: {_get(result, 'failures')} existing rows violate "
                  f"{constraint} on {relation}")
            for row in _get(result, "sample") or []:
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print(f"Preflight: could not check {constraint} on {relation}: "
                  f"{_get(result, 'message')}")
    print(f"Preflight: {len(results)} constraint(s) checked, {violated} violated")
    return violated > 0


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

_SECRET_KEYS = {"password", "private_key_passphrase", "token", "client_secret",
                "keyfile_json", "dsn"}


def _is_secret(key):
    lowered = str(key).lower()
    return lowered in _SECRET_KEYS or any(w in lowered for w in ("password", "secret", "token"))


def _profiles_dir(args, project_dir):
    if getattr(args, "profiles_dir", None):
        return os.path.abspath(args.profiles_dir)
    candidates = [os.environ.get("DMT_PROFILES_DIR"), project_dir,
                  os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return os.path.abspath(candidate)
    return None


def _cmd_debug(args, repo_root):
    manifest_types = _dep("manifest_types", repo_root)
    _, ctx = _setup(args, repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    project_dir = _get(ctx, "project_dir")
    print(f"dmt version: {manifest_types.dmt_version()}")
    print(f"project: {_get(project, 'name')}")
    print(f"project dir: {project_dir}")
    print(f"profiles dir: {_profiles_dir(args, project_dir)}")
    print(f"profile: {_get(target, 'profile_name')}")
    print(f"target: {_get(target, 'target_name')}")
    print(f"type: {_get(target, 'type')}")
    print(f"schema: {_get(target, 'schema')}")
    print(f"database: {_get(target, 'database')}")
    print("credentials:")
    for key, value in (_get(target, "credentials") or {}).items():
        print(f"  {key}: {'***' if _is_secret(key) else value}")
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    try:
        conn = _connect(ctx, repo_root)
        try:
            conn.query(sql)
        finally:
            conn.close()
    except Exception as exc:
        print(f"Connection test: FAILED {exc}")
        return 4
    print("Connection test: OK")
    return 0


def _print_plan(plan, planner):
    sql = planner.render_sql(plan).rstrip("\n")
    if sql:
        print(sql)
    for warning in _get(plan, "warnings") or []:
        print(f"Warning: {warning}")
    if _get(plan, "steps"):
        summary = _get(plan, "summary") or {}
        print(f"Plan: {_get(summary, 'additive', 0)} to add, {_get(summary, 'safe', 0)} safe, "
              f"{_get(summary, 'destructive', 0)} destructive")
    else:
        print("No changes.")


def _cmd_plan(args, repo_root):
    planner = _dep("migration_planner", repo_root)
    compile_task, ctx = _setup(args, repo_root)
    manifest = _compile(compile_task, ctx, repo_root)
    if manifest is None:
        return 1
    selected = _selection(args, manifest, repo_root)
    conn = None if args.offline else _connect(ctx, repo_root)
    try:
        try:
            plan, catalog = _build_plan(args, ctx, manifest, selected, conn, repo_root)
        except planner.PlanError as exc:
            _print_messages(exc, sys.stderr)
            return 1
        planner.write_plan(plan, _get(ctx, "target_dir"))
        _print_plan(plan, planner)
        if args.preflight and _preflight(plan, manifest, catalog, _get(ctx, "dialect"), conn,
                                         args.sample_size, repo_root):
            return 1
    finally:
        if conn is not None:
            conn.close()
    if args.detailed_exitcode and _get(plan, "steps"):
        return 2
    return 0


def _print_runs(steps):
    groups = []
    for step in steps:
        key = (_get(step, "description"), _get(step, "kind"),
               _get(step, "classification"), _get(step, "unique_id"))
        index = _get(step, "index")
        if groups and groups[-1][0] == key:
            groups[-1][2] = index
        else:
            groups.append([key, index, index])
    for key, first, last in groups:
        label = f"[{first}]" if first == last else f"[{first}-{last}]"
        print(f"  {label} {key[0]}")


def _cmd_apply(args, repo_root):
    start = time.monotonic()
    planner = _dep("migration_planner", repo_root)
    executor = _dep("deploy_executor", repo_root)
    compile_task, ctx = _setup(args, repo_root)
    manifest = _compile(compile_task, ctx, repo_root)
    if manifest is None:
        return 1
    selected = _selection(args, manifest, repo_root)
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    target_dir = _get(ctx, "target_dir")
    conn = _connect(ctx, repo_root)
    try:
        try:
            plan, catalog = _build_plan(args, ctx, manifest, selected, conn, repo_root)
            if args.plan:
                saved = planner.read_plan(args.plan)
                if ([_get(s, "sql") for s in _get(saved, "steps") or []]
                        != [_get(s, "sql") for s in _get(plan, "steps") or []]):
                    print("plan is stale: re-run dmt plan", file=sys.stderr)
                    return 2
                plan = saved
        except planner.PlanError as exc:
            _print_messages(exc, sys.stderr)
            return 1
        if args.preflight and _preflight(plan, manifest, catalog, dialect, conn,
                                         args.sample_size, repo_root):
            print("Apply refused: existing rows violate constraints the plan would enforce",
                  file=sys.stderr)
            return 2
        try:
            result = executor.apply(
                plan, conn, dialect, manifest=manifest, audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_get(project, "on_apply_start"),
                hooks_end=_get(project, "on_apply_end"),
                break_lock=args.break_lock, repo_root=repo_root)
        except (executor.PolicyRefused, executor.LockHeld):
            _write_run_results(target_dir, run_results("apply", "refused", [],
                                                       time.monotonic() - start))
            raise
        status = _get(result, "status")
        steps = _get(result, "steps") or []
        descriptions = {_get(s, "index"): _get(s, "description")
                        for s in _get(plan, "steps") or []}
        for step in steps:
            index = _get(step, "index")
            print(f"{index} {_get(step, 'status')} {descriptions.get(index, '')}")
        code = 0
        run_status = status
        if status == "success":
            print(f"Apply complete: {len(steps)} step(s)")
        else:
            failed = next((s for s in steps if _get(s, "status") == "error"), {})
            print(f"Apply failed at step {_get(failed, 'index')}: {_get(failed, 'message')}")
            code = 1
        if status == "success" and steps and not args.skip_convergence_check:
            fresh_catalog = _introspect(ctx, manifest, conn, repo_root)
            fresh = planner.plan(manifest, fresh_catalog, dialect, previous=manifest,
                                 select=selected, repo_root=repo_root)
            left = _get(fresh, "steps") or []
            if left:
                print(f"Apply did not converge: a fresh plan still has {len(left)} step(s):")
                _print_runs(left)
                run_status = "not_converged"
                code = 1
            else:
                print("Converged: a fresh plan has no changes.")
    finally:
        conn.close()
    results = [{"index": _get(s, "index"), "kind": _get(s, "kind"),
                "unique_id": _get(s, "unique_id"), "status": _get(s, "status"),
                "message": _get(s, "message"), "duration_ms": _get(s, "duration_ms"),
                "sql": _get(s, "sql")} for s in steps]
    _write_run_results(target_dir, run_results("apply", run_status, results,
                                               time.monotonic() - start))
    return code


def _cmd_fixtures(ctx, manifest, modes, selected, start, repo_root):
    fixtures_mod = _dep("constraint_fixtures", repo_root)
    try:
        fixtures = fixtures_mod.load_fixtures(
            _get(ctx, "project_dir"), _get(_get(ctx, "project"), "fixture_paths"), manifest)
    except fixtures_mod.FixtureError as exc:
        _print_messages(exc, sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _connect(ctx, repo_root)
    try:
        run = fixtures_mod.run_fixtures(fixtures, manifest, modes, conn, _get(ctx, "dialect"),
                                        select=selected, repo_root=repo_root)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for result in results:
        status = _get(result, "status")
        name = _get(result, "name")
        message = _get(result, "message")
        if status == "pass":
            print(f"PASS {name} ({message})")
        elif status == "fail":
            print(f"FAIL {name}: {message}")
        else:
            print(f"ERROR {name}: {message}")
    summary = _get(run, "summary") or {}
    print(f"Fixtures: {_get(summary, 'pass', 0)} passed, {_get(summary, 'fail', 0)} failed, "
          f"{_get(summary, 'error', 0)} errored")
    run_status = _get(run, "status")
    _write_run_results(_get(ctx, "target_dir"),
                       run_results("test", run_status, [_as_dict(r) for r in results],
                                   time.monotonic() - start))
    return 1 if run_status == "fail" else 0


def _cmd_test(args, repo_root):
    start = time.monotonic()
    compile_task, ctx = _setup(args, repo_root)
    manifest = _compile(compile_task, ctx, repo_root)
    if manifest is None:
        return 1
    selected = _selection(args, manifest, repo_root)
    dialect = _get(ctx, "dialect")
    modes = _modes(manifest, selected, dialect, repo_root)
    if args.fixtures:
        return _cmd_fixtures(ctx, manifest, modes, selected, start, repo_root)
    integrity = _dep("integrity_tests", repo_root)
    conn = _connect(ctx, repo_root)
    try:
        tests = integrity.build_tests(manifest, modes, dialect, select=selected,
                                      include_native=args.all, repo_root=repo_root)
        run = integrity.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for result in results:
        status = _get(result, "status")
        name = _get(result, "name")
        if status == "pass":
            print(f"PASS {name}")
        elif status == "fail":
            print(f"FAIL {name} ({_get(result, 'failures')} violating rows)")
        else:
            print(f"ERROR {name}: {_get(result, 'message')}")
    summary = _get(run, "summary") or {}
    print(f"Tests: {_get(summary, 'pass', 0)} passed, {_get(summary, 'fail', 0)} failed, "
          f"{_get(summary, 'error', 0)} errored")
    run_status = _get(run, "status")
    _write_run_results(_get(ctx, "target_dir"),
                       run_results("test", run_status, [_as_dict(r) for r in results],
                                   time.monotonic() - start))
    return 1 if run_status == "fail" else 0


def _cmd_unlock(args, repo_root):
    executor = _dep("deploy_executor", repo_root)
    _, ctx = _setup(args, repo_root)
    conn = _connect(ctx, repo_root)
    try:
        count = executor.release_lock(
            conn, _get(ctx, "dialect"), _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"), _get(_get(ctx, "target"), "target_name"),
            repo_root=repo_root)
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


def _exit_code(exc):
    if _named(exc, "ConfigError", "SelectorError"):
        return 3
    if _named(exc, "ConnectionFailed"):
        return 4
    if _named(exc, "PolicyRefused", "LockHeld"):
        return 2
    return 1


def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in _VERBS:
        sys.stderr.write(_USAGE)
        return 3
    verb = argv[0]
    try:
        parser = _build_parser(verb, _dep("compile_task", repo_root))
        try:
            args = parser.parse_args(argv[1:])
        except SystemExit as exc:
            return 0 if exc.code == 0 else 3
        if verb == "plan" and args.preflight and args.offline:
            print("--preflight needs a connection; it cannot be combined with --offline",
                  file=sys.stderr)
            return 3
        return _VERBS[verb](args, repo_root)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return _exit_code(exc)
