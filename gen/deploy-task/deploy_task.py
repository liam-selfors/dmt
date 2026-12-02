"""dmt verbs that touch a warehouse: debug, plan, apply, test, unlock."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time

_VERBS = ("debug", "plan", "apply", "test", "unlock")
_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]"

_EXIT_BY_ERROR = {
    "ConfigError": 3,
    "SelectorError": 3,
    "ConnectionFailed": 4,
    "PolicyRefused": 2,
    "LockHeld": 2,
}

_SECRET_KEYS = {
    "password",
    "private_key_passphrase",
    "token",
    "client_secret",
    "keyfile_json",
    "dsn",
}

HELP_SELECT = "Include the entities these selectors match (repeatable)"
HELP_EXCLUDE = "Leave out the entities these selectors match (repeatable)"
HELP_STATE = "Read the previous manifest from DIR/manifest.json instead of the audit table"
HELP_OFFLINE = "Plan against an empty catalog without connecting"
HELP_DETAILED = "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)"
HELP_PREFLIGHT = (
    "Count existing rows that violate each constraint the plan would enforce, "
    "and stop before applying if any do"
)
HELP_SKIP_CONVERGENCE = "Do not re-plan after a successful apply to confirm nothing is left to change"
HELP_ALLOW_DESTRUCTIVE = "Allow steps that drop or rebuild objects or narrow types"
HELP_PLAN = "Apply this saved plan.json, refused when it is stale"
HELP_BREAK_LOCK = "Release a stale deploy lock before applying"
HELP_ALL = "Also test constraints the target enforces natively, and NOT NULL columns"
HELP_SAMPLE_SIZE = "Violating rows to report per failing test (default: 5)"
HELP_FIXTURES = "Run the project's constraint fixtures instead of the integrity tests"


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _dep(module_name, repo_root):
    slug = module_name.replace("_", "-")
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(obj):
    return obj if isinstance(obj, dict) else dataclasses.asdict(obj)


# --------------------------------------------------------------------------
# Argument parsing
# --------------------------------------------------------------------------

class _UsageError(Exception):
    pass


class _HelpExit(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        raise _HelpExit()


def _positive_int(text):
    value = int(text)
    if value < 1:
        raise ValueError(text)
    return value


def _build_parser(verb, ct):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", metavar="S", nargs="+", action="append",
                       default=None, help=HELP_SELECT)
        p.add_argument("--exclude", metavar="S", nargs="+", action="append",
                       default=None, help=HELP_EXCLUDE)
    if verb in ("plan", "apply"):
        p.add_argument("--state", metavar="DIR", default=None, help=HELP_STATE)
    if verb == "plan":
        p.add_argument("--offline", action="store_true", help=HELP_OFFLINE)
        p.add_argument("--detailed-exitcode", action="store_true", help=HELP_DETAILED)
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true", help=HELP_PREFLIGHT)
    if verb == "apply":
        p.add_argument("--skip-convergence-check", action="store_true",
                       help=HELP_SKIP_CONVERGENCE)
        p.add_argument("--allow-destructive", action="store_true",
                       help=HELP_ALLOW_DESTRUCTIVE)
        p.add_argument("--plan", metavar="FILE", default=None, help=HELP_PLAN)
        p.add_argument("--break-lock", action="store_true", help=HELP_BREAK_LOCK)
    if verb == "test":
        p.add_argument("--all", action="store_true", help=HELP_ALL)
        p.add_argument("--fixtures", action="store_true", help=HELP_FIXTURES)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", metavar="N", type=_positive_int, default=None,
                       help=HELP_SAMPLE_SIZE)
    return p


def _flatten(groups):
    return [value for group in groups for value in group] if groups else None


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------

def run_results(command, status, results, elapsed_seconds):
    return _run_results(command, status, results, elapsed_seconds, None)


def _run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _dep("manifest_types", repo_root)
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": list(results),
    }


def _write_run_results(ctx, command, status, results, started, repo_root):
    data = _run_results(command, status, results, time.monotonic() - started, repo_root)
    target_dir = _get(ctx, "target_dir")
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
        fh.write("\n")


def _compile(ctx, repo_root):
    ct = _dep("compile_task", repo_root)
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    ct.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    return _get(outcome, "manifest") if _get(outcome, "ok") else None


def _state_manifest(args, repo_root):
    if args.state:
        return _dep("state_compare", repo_root).load_state(args.state, repo_root=repo_root)
    return None


def _selection(args, manifest, previous, repo_root):
    if not (args.select or args.exclude):
        return None
    se = _dep("selector_engine", repo_root)
    return list(se.select(manifest, _flatten(args.select), _flatten(args.exclude),
                          previous=previous, repo_root=repo_root))


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _connect(ctx, repo_root):
    return _dep("connectors", repo_root).connect(_get(ctx, "target"), repo_root=repo_root)


def _catalog(ctx, manifest, conn, repo_root):
    ci = _dep("catalog_introspector", repo_root)
    return ci.introspect(conn, _get(ctx, "dialect"), ci.schemas_for(manifest, extra=[]),
                         database=_get(_get(ctx, "target"), "database"),
                         repo_root=repo_root)


def _read_previous(ctx, conn, repo_root):
    de = _dep("deploy_executor", repo_root)
    return de.read_previous(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                            _get(_get(ctx, "project"), "name"),
                            _get(_get(ctx, "target"), "target_name"),
                            repo_root=repo_root)


def _print_plan_error(err):
    for message in _get(err, "messages") or []:
        print(message, file=sys.stderr)


def _preflight(manifest, plan, catalog, conn, dialect, sample_size, repo_root):
    mt = _dep("manifest_types", repo_root)
    it = _dep("integrity_tests", repo_root)
    nodes = _get(manifest, "nodes") or {}
    enforcement = _get(plan, "enforcement") or {}
    targets = set()
    for step in _get(plan, "steps") or []:
        uid = _get(step, "unique_id")
        kind = _get(step, "kind")
        modes = _get(enforcement, uid) or {}
        reasons = _get(step, "reasons") or []
        if kind == "add_constraint":
            targets.update((uid, _get(r, "constraint")) for r in reasons
                           if _get(modes, _get(r, "constraint")) == "native")
        elif kind == "alter_column_nullable":
            targets.update((uid, _get(r, "column")) for r in reasons
                           if _get(_get(r, "detail") or {}, "nullable") is False)
        elif kind == "rebuild_table":
            targets.update((uid, name) for name, mode in modes.items() if mode == "native")
            targets.update((uid, _get(c, "name"))
                           for c in _get(_get(nodes, uid), "columns") or []
                           if not _get(c, "nullable"))
    catalog_keys = {mt.relation_key(n).lower()
                    for n in (_get(catalog, "nodes") or {}).values()}
    entities = sorted({uid for uid, _ in targets
                       if mt.relation_key(_get(nodes, uid)).lower() in catalog_keys})
    tests = [t for t in it.build_tests(manifest, enforcement, dialect, select=entities,
                                       include_native=True, repo_root=repo_root)
             if (_get(t, "unique_id"), _get(t, "constraint")) in targets]
    run = it.run_tests(tests, conn, dialect, sample_size=sample_size or 5)
    results = _get(run, "results") or []
    violated = 0
    for r in results:
        status = _get(r, "status")
        key = mt.relation_key(_get(nodes, _get(r, "unique_id")))
        if status == "fail":
            violated += 1
            print(f"Preflight: {_get(r, 'failures')} existing rows violate "
                  f"{_get(r, 'constraint')} on {key}")
            for row in _get(r, "sample") or []:
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print(f"Preflight: could not check {_get(r, 'constraint')} on {key}: "
                  f"{_get(r, 'message')}")
    print(f"Preflight: {len(results)} constraint(s) checked, {violated} violated")
    return violated > 0


def _profiles_dir(args, project_dir):
    candidates = [
        getattr(args, "profiles_dir", None),
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        os.path.join(os.path.expanduser("~"), ".dmt"),
        os.path.join(os.path.expanduser("~"), ".dbt"),
    ]
    return next((os.path.abspath(c) for c in candidates
                 if c and os.path.isfile(os.path.join(c, "profiles.yml"))), None)


# --------------------------------------------------------------------------
# Verbs
# --------------------------------------------------------------------------

def _cmd_debug(args, ctx, repo_root):
    mt = _dep("manifest_types", repo_root)
    cn = _dep("connectors", repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    print(f"dmt version: {mt.dmt_version()}")
    print(f"project: {_get(project, 'name')}")
    print(f"project dir: {_get(ctx, 'project_dir')}")
    print(f"profiles dir: {_profiles_dir(args, _get(ctx, 'project_dir'))}")
    print(f"profile: {_get(target, 'profile_name')}")
    print(f"target: {_get(target, 'target_name')}")
    print(f"  type: {_get(target, 'type')}")
    print(f"  schema: {_get(target, 'schema')}")
    print(f"  database: {_get(target, 'database')}")
    for key, value in (_get(target, "credentials") or {}).items():
        print(f"  {key}: {'***' if key in _SECRET_KEYS else value}")
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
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


def _cmd_plan(args, ctx, repo_root):
    mp = _dep("migration_planner", repo_root)
    mt = _dep("manifest_types", repo_root)
    manifest = _compile(ctx, repo_root)
    if manifest is None:
        return 1
    state = _state_manifest(args, repo_root)
    selection = _selection(args, manifest, state, repo_root)
    dialect = _get(ctx, "dialect")
    conn = None if args.offline else _connect(ctx, repo_root)
    try:
        if args.offline:
            catalog = mt.Manifest()
        else:
            catalog = _catalog(ctx, manifest, conn, repo_root)
        if args.state:
            previous = state
        elif args.offline:
            previous = None
        else:
            previous = _read_previous(ctx, conn, repo_root)
        try:
            plan = mp.plan(manifest, catalog, dialect, previous=previous,
                           select=selection, repo_root=repo_root)
        except mp.PlanError as err:
            _print_plan_error(err)
            return 1
        mp.write_plan(plan, _get(ctx, "target_dir"))
        text = mp.render_sql(plan)
        if text:
            print(text)
        steps = _get(plan, "steps") or []
        summary = _get(plan, "summary") or {}
        if steps:
            print(f"Plan: {_get(summary, 'additive', 0)} to add, "
                  f"{_get(summary, 'safe', 0)} safe, "
                  f"{_get(summary, 'destructive', 0)} destructive")
        else:
            print("No changes.")
        if args.preflight and _preflight(manifest, plan, catalog, conn, dialect,
                                         args.sample_size, repo_root):
            return 1
        if args.detailed_exitcode:
            return 2 if steps else 0
        return 0
    finally:
        if conn is not None:
            conn.close()


def _converge(ctx, manifest, selection, conn, repo_root):
    mp = _dep("migration_planner", repo_root)
    catalog = _catalog(ctx, manifest, conn, repo_root)
    fresh = mp.plan(manifest, catalog, _get(ctx, "dialect"), previous=manifest,
                    select=selection, repo_root=repo_root)
    steps = list(_get(fresh, "steps") or [])
    if not steps:
        print("Converged: a fresh plan has no changes.")
        return False
    print(f"Apply did not converge: a fresh plan still has {len(steps)} step(s):")
    runs = []
    for step in steps:
        key = tuple(_get(step, k) for k in ("description", "kind", "classification", "unique_id"))
        index = _get(step, "index")
        if runs and runs[-1][0] == key:
            runs[-1][2] = index
        else:
            runs.append([key, index, index])
    for key, first, last in runs:
        label = f"[{first}]" if first == last else f"[{first}-{last}]"
        print(f"  {label} {key[0]}")
    return True


def _cmd_apply(args, ctx, repo_root):
    started = time.monotonic()
    mp = _dep("migration_planner", repo_root)
    de = _dep("deploy_executor", repo_root)
    manifest = _compile(ctx, repo_root)
    if manifest is None:
        return 1
    state = _state_manifest(args, repo_root)
    selection = _selection(args, manifest, state, repo_root)
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    conn = _connect(ctx, repo_root)
    try:
        catalog = _catalog(ctx, manifest, conn, repo_root)
        previous = state if args.state else _read_previous(ctx, conn, repo_root)
        try:
            plan = mp.plan(manifest, catalog, dialect, previous=previous,
                           select=selection, repo_root=repo_root)
            if args.plan:
                saved = mp.read_plan(args.plan)
                saved_sql = [_get(s, "sql") for s in _get(saved, "steps") or []]
                fresh_sql = [_get(s, "sql") for s in _get(plan, "steps") or []]
                if saved_sql != fresh_sql:
                    print("plan is stale: re-run dmt plan", file=sys.stderr)
                    return 2
                plan = saved
        except mp.PlanError as err:
            _print_plan_error(err)
            return 1
        if args.preflight and _preflight(manifest, plan, catalog, conn, dialect,
                                         args.sample_size, repo_root):
            print("Apply refused: existing rows violate constraints the plan would enforce",
                  file=sys.stderr)
            return 2
        try:
            result = de.apply(plan, conn, dialect, manifest=manifest,
                              audit_schema=_audit_schema(ctx),
                              allow_destructive=args.allow_destructive,
                              hooks_start=_get(project, "on_apply_start"),
                              hooks_end=_get(project, "on_apply_end"),
                              break_lock=args.break_lock,
                              repo_root=repo_root)
        except (de.PolicyRefused, de.LockHeld) as exc:
            print(str(exc), file=sys.stderr)
            _write_run_results(ctx, "apply", "refused", [], started, repo_root)
            return 2
        descriptions = {_get(s, "index"): _get(s, "description")
                        for s in _get(plan, "steps") or []}
        step_results = list(_get(result, "steps") or [])
        results = []
        for st in step_results:
            index = _get(st, "index")
            print(f"{index} {_get(st, 'status')} {descriptions.get(index, '')}")
            results.append({
                "index": index,
                "kind": _get(st, "kind"),
                "unique_id": _get(st, "unique_id"),
                "status": _get(st, "status"),
                "message": _get(st, "message"),
                "duration_ms": _get(st, "duration_ms"),
                "sql": _get(st, "sql"),
            })
        if _get(result, "status") == "success":
            print(f"Apply complete: {len(step_results)} step(s)")
            status, code = "success", 0
            if step_results and not args.skip_convergence_check and _converge(
                    ctx, manifest, selection, conn, repo_root):
                status, code = "not_converged", 1
        else:
            failed = next((s for s in step_results if _get(s, "status") == "error"), {})
            print(f"Apply failed at step {_get(failed, 'index')}: {_get(failed, 'message')}")
            status, code = "error", 1
        _write_run_results(ctx, "apply", status, results, started, repo_root)
        return code
    finally:
        conn.close()


def _run_fixture_tests(args, ctx, manifest, modes, selection, started, repo_root):
    cf = _dep("constraint_fixtures", repo_root)
    project = _get(ctx, "project")
    try:
        fixtures = cf.load_fixtures(_get(ctx, "project_dir"),
                                    _get(project, "fixture_paths"), manifest)
    except cf.FixtureError as err:
        for message in _get(err, "messages") or []:
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _connect(ctx, repo_root)
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, _get(ctx, "dialect"),
                              select=selection, repo_root=repo_root)
    finally:
        conn.close()
    results = [_as_dict(r) for r in _get(run, "results") or []]
    for r in results:
        if r["status"] == "pass":
            print(f"PASS {r['name']} ({r['message']})")
        elif r["status"] == "fail":
            print(f"FAIL {r['name']}: {r['message']}")
        else:
            print(f"ERROR {r['name']}: {r['message']}")
    summary = _get(run, "summary") or {}
    print(f"Fixtures: {_get(summary, 'pass', 0)} passed, {_get(summary, 'fail', 0)} failed, "
          f"{_get(summary, 'error', 0)} errored")
    status = _get(run, "status")
    _write_run_results(ctx, "test", status, results, started, repo_root)
    return 1 if status == "fail" else 0


def _cmd_test(args, ctx, repo_root):
    started = time.monotonic()
    dc = _dep("dialect_core", repo_root)
    it = _dep("integrity_tests", repo_root)
    manifest = _compile(ctx, repo_root)
    if manifest is None:
        return 1
    selection = _selection(args, manifest, None, repo_root)
    dialect = _get(ctx, "dialect")
    capabilities = _get(dialect, "capabilities")
    modes = {}
    for uid, node in (_get(manifest, "nodes") or {}).items():
        if _get(node, "resource_type") == "entity" and (selection is None or uid in selection):
            resolved = dc.resolve_enforcement(node, capabilities, strict=False)
            modes[uid] = _get(resolved, "modes")
    if args.fixtures:
        return _run_fixture_tests(args, ctx, manifest, modes, selection, started, repo_root)
    conn = _connect(ctx, repo_root)
    try:
        tests = it.build_tests(manifest, modes, dialect, select=selection,
                               include_native=args.all, repo_root=repo_root)
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = [_as_dict(r) for r in _get(run, "results") or []]
    for r in results:
        if r["status"] == "pass":
            print(f"PASS {r['name']}")
        elif r["status"] == "fail":
            print(f"FAIL {r['name']} ({r['failures']} violating rows)")
        else:
            print(f"ERROR {r['name']}: {r['message']}")
    summary = _get(run, "summary") or {}
    print(f"Tests: {_get(summary, 'pass', 0)} passed, {_get(summary, 'fail', 0)} failed, "
          f"{_get(summary, 'error', 0)} errored")
    status = _get(run, "status")
    _write_run_results(ctx, "test", status, results, started, repo_root)
    return 1 if status == "fail" else 0


def _cmd_unlock(args, ctx, repo_root):
    de = _dep("deploy_executor", repo_root)
    conn = _connect(ctx, repo_root)
    try:
        count = de.release_lock(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                                _get(_get(ctx, "project"), "name"),
                                _get(_get(ctx, "target"), "target_name"),
                                repo_root=repo_root)
    finally:
        conn.close()
    print(f"Released {count} lock(s)")
    return 0


_COMMANDS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in _VERBS:
        print(_USAGE, file=sys.stderr)
        return 3
    verb = argv[0]
    try:
        ct = _dep("compile_task", repo_root)
        parser = _build_parser(verb, ct)
        try:
            args = parser.parse_args(argv[1:])
        except _HelpExit:
            return 0
        except _UsageError as err:
            parser.print_usage(sys.stderr)
            print(f"{parser.prog}: error: {err}", file=sys.stderr)
            return 3
        if getattr(args, "preflight", False) and getattr(args, "offline", False):
            print("--preflight needs a connection; it cannot be combined with --offline",
                  file=sys.stderr)
            return 3
        ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
        return _COMMANDS[verb](args, ctx, repo_root)
    except Exception as exc:
        names = [cls.__name__ for cls in type(exc).__mro__]
        code = next((_EXIT_BY_ERROR[n] for n in names if n in _EXIT_BY_ERROR), 1)
        print(f"error: {exc}", file=sys.stderr)
        return code
