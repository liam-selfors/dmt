"""dmt verbs that touch a warehouse: debug, plan, apply, test, unlock."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time

VERBS = ("debug", "plan", "apply", "test", "unlock")

USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"

_SECRET_MARKERS = ("password", "secret", "token", "passphrase", "keyfile_json", "dsn")


# ---------------------------------------------------------------------------
# dependency loading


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
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.dirname(pkg_init)]
    else:
        path = os.path.join(base, name + ".py")
        search = None
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == real:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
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


# ---------------------------------------------------------------------------
# argument parsing


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(self.format_usage() + "%s: error: %s\n" % (self.prog, message))


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % text)
    return value


def _build_parser(verb, compile_task):
    parser = _Parser(prog="dmt " + verb, allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    if verb in ("plan", "apply", "test"):
        parser.add_argument("--select", "-s", nargs="+", action="append", default=None)
        parser.add_argument("--exclude", nargs="+", action="append", default=None)
    if verb in ("plan", "apply"):
        parser.add_argument("--state", default=None)
    if verb == "plan":
        parser.add_argument("--offline", action="store_true", default=False)
    if verb == "apply":
        parser.add_argument("--allow-destructive", action="store_true", default=False)
        parser.add_argument("--plan", default=None)
        parser.add_argument("--break-lock", action="store_true", default=False)
    if verb == "test":
        parser.add_argument("--all", action="store_true", default=False)
        parser.add_argument("--sample-size", type=_positive_int, default=5)
    return parser


def _flatten(groups):
    if not groups:
        return []
    return [item for group in groups for item in group]


# ---------------------------------------------------------------------------
# exit-code mapping


def _code_for(exc):
    names = {cls.__name__ for cls in type(exc).__mro__}
    if names & {"ConfigError", "SelectorError"}:
        return 3
    if "ConnectionFailed" in names:
        return 4
    if names & {"PolicyRefused", "LockHeld"}:
        return 2
    return 1


# ---------------------------------------------------------------------------
# run results


def _run_results(command, status, results, elapsed_seconds, repo_root):
    manifest_types = _load("manifest-types", "manifest_types", repo_root)
    return {
        "metadata": manifest_types.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def run_results(command, status, results, elapsed_seconds):
    return _run_results(command, status, results, elapsed_seconds, None)


def _write_run_results(target_dir, data):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)


# ---------------------------------------------------------------------------
# shared steps


def _context(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    return compile_task, ctx


def _compile(compile_task, ctx, repo_root):
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    if not _get(outcome, "ok"):
        compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
        return None
    return _get(outcome, "manifest")


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _load_state(args, repo_root):
    state_dir = getattr(args, "state", None)
    if state_dir:
        state_compare = _load("state-compare", "state_compare", repo_root)
        return state_compare.load_state(state_dir, repo_root=repo_root)
    return None


def _selection(args, manifest, state_manifest, repo_root):
    select = _flatten(getattr(args, "select", None))
    exclude = _flatten(getattr(args, "exclude", None))
    if select or exclude:
        selector_engine = _load("selector-engine", "selector_engine", repo_root)
        return selector_engine.select(
            manifest, select, exclude, previous=state_manifest, repo_root=repo_root
        )
    return None


def _print_plan_error(exc):
    for message in _get(exc, "messages") or [str(exc)]:
        print(message, file=sys.stderr)


def _compute_plan(ctx, manifest, conn, selected, state_manifest, args, repo_root):
    """Catalog + previous manifest + planner.  conn is None when offline."""
    planner = _load("migration-planner", "migration_planner", repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    if conn is None:
        manifest_types = _load("manifest-types", "manifest_types", repo_root)
        catalog = manifest_types.Manifest(metadata=manifest_types.new_metadata())
    else:
        introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
        catalog = introspector.introspect(
            conn,
            dialect,
            introspector.schemas_for(manifest, extra=[]),
            database=_get(target, "database"),
            repo_root=repo_root,
        )
    previous = state_manifest
    if getattr(args, "state", None) is None and conn is not None:
        executor = _load("deploy-executor", "deploy_executor", repo_root)
        previous = executor.read_previous(
            conn,
            dialect,
            _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"),
            _get(target, "target_name"),
            repo_root=repo_root,
        )
    return planner.plan(
        manifest, catalog, dialect, previous=previous, select=selected, repo_root=repo_root
    )


# ---------------------------------------------------------------------------
# verbs


def _cmd_debug(args, repo_root):
    compile_task, ctx = _context(args, repo_root)
    manifest_types = _load("manifest-types", "manifest_types", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    project_dir = _get(ctx, "project_dir")
    profiles_dir = getattr(args, "profiles_dir", None) or _get(ctx, "profiles_dir") or project_dir
    print("dmt version: %s" % manifest_types.dmt_version())
    print("project: %s" % _get(project, "name"))
    print("project dir: %s" % project_dir)
    print("profiles dir: %s" % profiles_dir)
    print("profile: %s" % _get(target, "profile_name"))
    print("target: %s" % _get(target, "target_name"))
    adapter_type = _get(target, "type")
    print("type: %s" % adapter_type)
    print("schema: %s" % _get(target, "schema"))
    print("database: %s" % _get(target, "database"))
    print("credentials:")
    for key, value in (_get(target, "credentials") or {}).items():
        lowered = key.lower()
        if any(marker in lowered for marker in _SECRET_MARKERS):
            value = "***"
        print("  %s: %s" % (key, value))
    sql = "SELECT 1 FROM DUAL" if adapter_type == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = connectors.connect(target, repo_root=repo_root)
        conn.query(sql)
    except Exception as exc:  # noqa: BLE001
        print("Connection test: FAILED %s" % exc)
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _cmd_plan(args, repo_root):
    compile_task, ctx = _context(args, repo_root)
    manifest = _compile(compile_task, ctx, repo_root)
    if manifest is None:
        return 1
    planner = _load("migration-planner", "migration_planner", repo_root)
    state_manifest = _load_state(args, repo_root)
    selected = _selection(args, manifest, state_manifest, repo_root)
    conn = None
    try:
        if not args.offline:
            connectors = _load("connectors", "connectors", repo_root)
            conn = connectors.connect(_get(ctx, "target"), repo_root=repo_root)
        try:
            p = _compute_plan(ctx, manifest, conn, selected, state_manifest, args, repo_root)
        except planner.PlanError as exc:
            _print_plan_error(exc)
            return 1
    finally:
        if conn is not None:
            conn.close()
    planner.write_plan(p, _get(ctx, "target_dir"))
    sql = planner.render_sql(p)
    if sql:
        print(sql)
    if not (_get(p, "steps") or []):
        print("No changes.")
    else:
        summary = _get(p, "summary") or {}
        print(
            "Plan: %s to add, %s safe, %s destructive"
            % (
                _get(summary, "additive", 0),
                _get(summary, "safe", 0),
                _get(summary, "destructive", 0),
            )
        )
    return 0


def _step_sql(p):
    return [_get(step, "sql") for step in (_get(p, "steps") or [])]


def _cmd_apply(args, repo_root):
    started = time.monotonic()
    compile_task, ctx = _context(args, repo_root)
    manifest = _compile(compile_task, ctx, repo_root)
    if manifest is None:
        return 1
    planner = _load("migration-planner", "migration_planner", repo_root)
    executor = _load("deploy-executor", "deploy_executor", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    project = _get(ctx, "project")
    target_dir = _get(ctx, "target_dir")
    state_manifest = _load_state(args, repo_root)
    selected = _selection(args, manifest, state_manifest, repo_root)
    conn = connectors.connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        try:
            fresh = _compute_plan(ctx, manifest, conn, selected, state_manifest, args, repo_root)
        except planner.PlanError as exc:
            _print_plan_error(exc)
            return 1
        p = fresh
        if args.plan:
            p = planner.read_plan(args.plan)
            if _step_sql(p) != _step_sql(fresh):
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                return 2
        try:
            result = executor.apply(
                p,
                conn,
                _get(ctx, "dialect"),
                manifest=manifest,
                audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_get(project, "on_apply_start"),
                hooks_end=_get(project, "on_apply_end"),
                break_lock=args.break_lock,
                repo_root=repo_root,
            )
        except (executor.PolicyRefused, executor.LockHeld):
            _write_run_results(
                target_dir,
                _run_results("apply", "refused", [], time.monotonic() - started, repo_root),
            )
            raise
    finally:
        conn.close()
    descriptions = {
        _get(step, "index"): _get(step, "description") for step in (_get(p, "steps") or [])
    }
    steps = _get(result, "steps") or []
    results = []
    failed = None
    for step in steps:
        index = _get(step, "index")
        status = _get(step, "status")
        print("%s %s %s" % (index, status, descriptions.get(index, _get(step, "kind"))))
        if status == "error" and failed is None:
            failed = step
        results.append(
            {
                "index": index,
                "kind": _get(step, "kind"),
                "unique_id": _get(step, "unique_id"),
                "status": status,
                "message": _get(step, "message"),
                "duration_ms": _get(step, "duration_ms"),
                "sql": _get(step, "sql"),
            }
        )
    status = _get(result, "status")
    if status == "success":
        print("Apply complete: %d step(s)" % len(steps))
    else:
        print(
            "Apply failed at step %s: %s"
            % (_get(failed, "index"), _get(failed, "message"))
        )
    _write_run_results(
        target_dir, _run_results("apply", status, results, time.monotonic() - started, repo_root)
    )
    return 0 if status == "success" else 1


def _cmd_test(args, repo_root):
    started = time.monotonic()
    compile_task, ctx = _context(args, repo_root)
    manifest = _compile(compile_task, ctx, repo_root)
    if manifest is None:
        return 1
    dialect_core = _load("dialect-core", "dialect_core", repo_root)
    integrity = _load("integrity-tests", "integrity_tests", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    dialect = _get(ctx, "dialect")
    selected = _selection(args, manifest, None, repo_root)
    nodes = _get(manifest, "nodes") or {}
    ids = selected if selected is not None else sorted(nodes)
    capabilities = _get(dialect, "capabilities")
    modes = {}
    for uid in ids:
        node = nodes.get(uid)
        if node is None or _get(node, "resource_type") != "entity":
            continue
        resolved = dialect_core.resolve_enforcement(node, capabilities, strict=False)
        modes[uid] = _get(resolved, "modes")
    tests = integrity.build_tests(
        manifest, modes, dialect, select=selected, include_native=args.all, repo_root=repo_root
    )
    conn = connectors.connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        run = integrity.run_tests(tests, conn, dialect, sample_size=args.sample_size)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for res in results:
        status = _get(res, "status")
        name = _get(res, "name")
        if status == "pass":
            print("PASS %s" % name)
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (name, _get(res, "failures")))
        else:
            print("ERROR %s: %s" % (name, _get(res, "message")))
    summary = _get(run, "summary") or {}
    print(
        "Tests: %s passed, %s failed, %s errored"
        % (_get(summary, "pass", 0), _get(summary, "fail", 0), _get(summary, "error", 0))
    )
    status = _get(run, "status")
    _write_run_results(
        _get(ctx, "target_dir"),
        _run_results(
            "test", status, [_as_dict(r) for r in results], time.monotonic() - started, repo_root
        ),
    )
    return 1 if status == "fail" else 0


def _cmd_unlock(args, repo_root):
    compile_task, ctx = _context(args, repo_root)
    executor = _load("deploy-executor", "deploy_executor", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    target = _get(ctx, "target")
    conn = connectors.connect(target, repo_root=repo_root)
    try:
        count = executor.release_lock(
            conn,
            _get(ctx, "dialect"),
            _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"),
            _get(target, "target_name"),
            repo_root=repo_root,
        )
    finally:
        conn.close()
    print("Released %s lock(s)" % count)
    return 0


_HANDLERS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}


# ---------------------------------------------------------------------------
# entry point


def main(argv, *, repo_root=None):
    argv = list(argv or [])
    if not argv or argv[0] not in VERBS:
        sys.stderr.write(USAGE)
        return 3
    verb = argv[0]
    try:
        compile_task = _load("compile-task", "compile_task", repo_root)
        parser = _build_parser(verb, compile_task)
        try:
            args = parser.parse_args(argv[1:])
        except _UsageError as exc:
            sys.stderr.write(str(exc))
            return 3
        return _HANDLERS[verb](args, repo_root)
    except Exception as exc:  # noqa: BLE001
        print("error: %s" % exc, file=sys.stderr)
        return _code_for(exc)
