"""dmt verbs that touch a warehouse: debug, plan, apply, test and unlock."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time


_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]"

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

_EXIT_CODES = {
    "ConfigError": 3,
    "SelectorError": 3,
    "ConnectionFailed": 4,
    "PolicyRefused": 2,
    "LockHeld": 2,
}

_SECRET_KEYS = {
    "password", "token", "client_secret", "private_key_passphrase",
    "keyfile_json", "dsn", "access_token", "private_key",
}
_SECRET_PARTS = ("password", "secret", "token", "passphrase")

_STALE = "plan is stale: re-run dmt plan"
_PREFLIGHT_REFUSED = "Apply refused: existing rows violate constraints the plan would enforce"


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not base or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


def _close(conn):
    if conn is not None:
        conn.close()


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _UsageError(Exception):
    pass


class _ExitRequest(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ExitRequest(status)


def _positive_int(text):
    value = int(text)
    if value < 1:
        raise ValueError(text)
    return value


_positive_int.__name__ = "positive integer"


def _build_parser(verb, cc):
    parser = _Parser(prog="dmt " + verb, allow_abbrev=False)
    cc.add_common_arguments(parser)
    if verb in ("plan", "apply", "test"):
        parser.add_argument("--select", "-s", nargs="+", action="append", metavar="S",
                            help=_HELP["select"])
        parser.add_argument("--exclude", nargs="+", action="append", metavar="S",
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


def _flat(values):
    return [item for group in (values or []) for item in group]


# ---------------------------------------------------------------------------
# Shared steps
# ---------------------------------------------------------------------------

def _compile(cc, ctx, repo_root):
    outcome = cc.compile_context(ctx, repo_root=repo_root)
    if not _get(outcome, "ok"):
        cc.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
        return None
    return _get(outcome, "manifest")


def _load_state(args, repo_root):
    if getattr(args, "state", None):
        sc = _load("state-compare", "state_compare", repo_root)
        return sc.load_state(args.state, repo_root=repo_root)
    return None


def _selection(args, manifest, previous, repo_root):
    sel = _flat(getattr(args, "select", None))
    exc = _flat(getattr(args, "exclude", None))
    if not (sel or exc):
        return None
    se = _load("selector-engine", "selector_engine", repo_root)
    return list(se.select(manifest, sel or None, exc or None, previous=previous,
                          repo_root=repo_root))


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _introspect(ctx, manifest, conn, repo_root):
    ci = _load("catalog-introspector", "catalog_introspector", repo_root)
    return ci.introspect(conn, _get(ctx, "dialect"), ci.schemas_for(manifest, extra=[]),
                         database=_get(_get(ctx, "target"), "database"),
                         repo_root=repo_root)


def _read_previous(ctx, conn, repo_root):
    de = _load("deploy-executor", "deploy_executor", repo_root)
    return de.read_previous(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                            _get(_get(ctx, "project"), "name"),
                            _get(_get(ctx, "target"), "target_name"),
                            repo_root=repo_root)


def _build_run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": list(results),
    }


def run_results(command, status, results, elapsed_seconds):
    return _build_run_results(command, status, results, elapsed_seconds, None)


def _write_run_results(ctx, command, status, results, t0, repo_root):
    elapsed = round(time.monotonic() - t0, 3)
    data = _build_run_results(command, status, results, elapsed, repo_root)
    target_dir = _get(ctx, "target_dir")
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
        fh.write("\n")


def _print_plan(mp, p):
    text = mp.render_sql(p)
    if text:
        print(text.rstrip("\n"))
    for warning in _get(p, "warnings") or []:
        print("Warning: " + str(warning))
    if _get(p, "steps"):
        summary = _get(p, "summary") or {}
        print("Plan: {} to add, {} safe, {} destructive".format(
            _get(summary, "additive") or 0, _get(summary, "safe") or 0,
            _get(summary, "destructive") or 0))
    else:
        print("No changes.")


# ---------------------------------------------------------------------------
# Preflight
# ---------------------------------------------------------------------------

def _preflight(p, manifest, catalog, conn, dialect, sample_size, repo_root):
    """Run the preflight checks; return True when existing rows violate one."""
    mt = _load("manifest-types", "manifest_types", repo_root)
    it = _load("integrity-tests", "integrity_tests", repo_root)
    enforcement = _get(p, "enforcement") or {}
    nodes = _get(manifest, "nodes") or {}
    targets = set()
    for step in _get(p, "steps") or []:
        kind = _get(step, "kind")
        uid = _get(step, "unique_id")
        modes = _get(enforcement, uid) or {}
        if kind == "add_constraint":
            for reason in _get(step, "reasons") or []:
                name = _get(reason, "constraint")
                if name and _get(modes, name) == "native":
                    targets.add((uid, name, False))
        elif kind == "alter_column_nullable":
            for reason in _get(step, "reasons") or []:
                if _get(_get(reason, "detail") or {}, "nullable") is False:
                    targets.add((uid, _get(reason, "column"), True))
        elif kind == "rebuild_table":
            for name, mode in modes.items():
                if mode == "native":
                    targets.add((uid, name, False))
            for column in _get(nodes.get(uid), "columns") or []:
                if not _get(column, "nullable"):
                    targets.add((uid, _get(column, "name"), True))

    tables = {mt.relation_key(n).lower() for n in (_get(catalog, "nodes") or {}).values()}
    entities = sorted({uid for uid, _, _ in targets
                       if uid in nodes and mt.relation_key(nodes[uid]).lower() in tables})
    tests = []
    if entities:
        tests = it.build_tests(manifest, enforcement, dialect, select=entities,
                               include_native=True, repo_root=repo_root)
    checks = [t for t in tests
              if (_get(t, "unique_id"), _get(t, "constraint"), _get(t, "kind") == "not_null")
              in targets and _get(t, "unique_id") in entities]
    run = it.run_tests(checks, conn, dialect, sample_size=sample_size or 5)
    results = _get(run, "results") or []
    violated = 0
    for result in results:
        status = _get(result, "status")
        constraint = _get(result, "constraint")
        rel = mt.relation_key(nodes[_get(result, "unique_id")])
        if status == "fail":
            violated += 1
            print("Preflight: {} existing rows violate {} on {}".format(
                _get(result, "failures"), constraint, rel))
            for row in _get(result, "sample") or []:
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print("Preflight: could not check {} on {}: {}".format(
                constraint, rel, _get(result, "message")))
    print("Preflight: {} constraint(s) checked, {} violated".format(len(results), violated))
    return violated > 0


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _is_secret(key):
    lowered = str(key).lower()
    return lowered in _SECRET_KEYS or any(part in lowered for part in _SECRET_PARTS)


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
    cc = _load("compile-task", "compile_task", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    ctx = cc.build_context(args, repo_root=repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    print("dmt version: " + str(mt.dmt_version()))
    print("Project: " + str(_get(project, "name")))
    print("Project directory: " + str(_get(ctx, "project_dir")))
    print("Profiles directory: " + str(_profiles_dir(args, _get(ctx, "project_dir"))))
    print("Profile: " + str(_get(target, "profile_name")))
    print("Target: " + str(_get(target, "target_name")))
    print("  type: " + str(_get(target, "type")))
    print("  schema: " + str(_get(target, "schema")))
    print("  database: " + str(_get(target, "database")))
    for key, value in (_get(target, "credentials") or {}).items():
        print("  {}: {}".format(key, "***" if _is_secret(key) else value))
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = connectors.connect(target, repo_root=repo_root)
        conn.query(sql)
    except Exception as exc:  # noqa: BLE001 - any failure is a failed connection test
        print("Connection test: FAILED " + str(exc))
        return 4
    finally:
        _close(conn)
    print("Connection test: OK")
    return 0


def _cmd_plan(args, repo_root):
    cc = _load("compile-task", "compile_task", repo_root)
    mp = _load("migration-planner", "migration_planner", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    ctx = cc.build_context(args, repo_root=repo_root)
    manifest = _compile(cc, ctx, repo_root)
    if manifest is None:
        return 1
    state_prev = _load_state(args, repo_root)
    select = _selection(args, manifest, state_prev, repo_root)
    dialect = _get(ctx, "dialect")
    conn = None
    try:
        if args.offline:
            catalog = mt.Manifest(metadata=mt.new_metadata())
            previous = state_prev
        else:
            conn = connectors.connect(_get(ctx, "target"), repo_root=repo_root)
            catalog = _introspect(ctx, manifest, conn, repo_root)
            previous = state_prev if args.state else _read_previous(ctx, conn, repo_root)
        try:
            p = mp.plan(manifest, catalog, dialect, previous=previous, select=select,
                        repo_root=repo_root)
        except mp.PlanError as exc:
            for message in exc.messages:
                print(message, file=sys.stderr)
            return 1
        mp.write_plan(p, _get(ctx, "target_dir"))
        _print_plan(mp, p)
        if args.preflight and _preflight(p, manifest, catalog, conn, dialect,
                                         args.sample_size, repo_root):
            return 1
        if args.detailed_exitcode:
            return 2 if _get(p, "steps") else 0
        return 0
    finally:
        _close(conn)


def _group_status(group, by_index):
    statuses = [by_index.get(_get(step, "index")) for step in _get(group, "steps") or []]
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _cmd_apply(args, repo_root):
    t0 = time.monotonic()
    cc = _load("compile-task", "compile_task", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    ctx = cc.build_context(args, repo_root=repo_root)
    manifest = _compile(cc, ctx, repo_root)
    if manifest is None:
        return 1
    state_prev = _load_state(args, repo_root)
    select = _selection(args, manifest, state_prev, repo_root)
    conn = connectors.connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        return _apply(args, ctx, manifest, state_prev, select, conn, t0, repo_root)
    finally:
        _close(conn)


def _apply(args, ctx, manifest, state_prev, select, conn, t0, repo_root):
    mp = _load("migration-planner", "migration_planner", repo_root)
    de = _load("deploy-executor", "deploy_executor", repo_root)
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")

    def refuse(message):
        print(message, file=sys.stderr)
        _write_run_results(ctx, "apply", "refused", [], t0, repo_root)
        return 2

    saved = mp.read_plan(args.plan) if args.plan else None
    catalog = _introspect(ctx, manifest, conn, repo_root)
    previous = state_prev if args.state else _read_previous(ctx, conn, repo_root)
    try:
        p = mp.plan(manifest, catalog, dialect, previous=previous, select=select,
                    repo_root=repo_root)
    except mp.PlanError as exc:
        for message in exc.messages:
            print(message, file=sys.stderr)
        return 1
    if saved is not None:
        saved_sql = [_get(s, "sql") for s in _get(saved, "steps") or []]
        fresh_sql = [_get(s, "sql") for s in _get(p, "steps") or []]
        if saved_sql != fresh_sql:
            return refuse(_STALE)
        p = saved
    if args.preflight and _preflight(p, manifest, catalog, conn, dialect,
                                     args.sample_size, repo_root):
        return refuse(_PREFLIGHT_REFUSED)

    try:
        result = de.apply(p, conn, dialect, manifest=manifest,
                          audit_schema=_audit_schema(ctx),
                          allow_destructive=args.allow_destructive,
                          hooks_start=_get(project, "on_apply_start"),
                          hooks_end=_get(project, "on_apply_end"),
                          break_lock=args.break_lock, repo_root=repo_root)
    except (de.PolicyRefused, de.LockHeld) as exc:
        return refuse(str(exc))

    step_results = _get(result, "steps") or []
    by_index = {_get(s, "index"): _get(s, "status") for s in step_results}
    groups = mp.group_steps(_get(p, "steps") or [])
    group_statuses = []
    for group in groups:
        status = _group_status(group, by_index)
        group_statuses.append(status)
        print("{} {} {}".format(_get(group, "label"), status, _get(group, "description")))

    status = _get(result, "status")
    rc = 0
    if status == "success":
        print("Apply complete: {} change(s)".format(len(groups)))
    elif status == "partial":
        validate = [st for g, st in zip(groups, group_statuses)
                    if _get((_get(g, "steps") or [None])[0], "phase") == "validate"]
        failed = [st for st in validate if st != "success"]
        print("Apply partly complete: {} of {} constraint validation(s) failed; those "
              "constraints are in place but existing rows were not checked".format(
                  len(failed), len(validate)))
        rc = 1
    else:
        failed_step = next((s for s in step_results if _get(s, "status") == "error"), None)
        print("Apply failed at step {}: {}".format(_get(failed_step, "index"),
                                                   _get(failed_step, "message")))
        rc = 1

    if status == "success" and _get(p, "steps") and not args.skip_convergence_check:
        catalog2 = _introspect(ctx, manifest, conn, repo_root)
        fresh = mp.plan(manifest, catalog2, dialect, previous=manifest, select=select,
                        repo_root=repo_root)
        if _get(fresh, "steps"):
            fresh_groups = mp.group_steps(_get(fresh, "steps"))
            print("Apply did not converge: a fresh plan still has {} change(s):".format(
                len(fresh_groups)))
            for group in fresh_groups:
                print("  {} {}".format(_get(group, "label"), _get(group, "description")))
            status = "not_converged"
            rc = 1
        else:
            print("Converged: a fresh plan has no changes.")

    results = [{
        "index": _get(s, "index"),
        "kind": _get(s, "kind"),
        "unique_id": _get(s, "unique_id"),
        "status": _get(s, "status"),
        "message": _get(s, "message"),
        "duration_ms": _get(s, "duration_ms"),
        "sql": _get(s, "sql"),
    } for s in step_results]
    _write_run_results(ctx, "apply", status, results, t0, repo_root)
    return rc


def _cmd_test(args, repo_root):
    t0 = time.monotonic()
    cc = _load("compile-task", "compile_task", repo_root)
    dc = _load("dialect-core", "dialect_core", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    ctx = cc.build_context(args, repo_root=repo_root)
    manifest = _compile(cc, ctx, repo_root)
    if manifest is None:
        return 1
    select = _selection(args, manifest, None, repo_root)
    dialect = _get(ctx, "dialect")
    capabilities = _get(dialect, "capabilities")
    modes = {}
    for uid, node in (_get(manifest, "nodes") or {}).items():
        if _get(node, "resource_type") == "entity" and (select is None or uid in select):
            modes[uid] = _get(dc.resolve_enforcement(node, capabilities, strict=False), "modes")

    if args.fixtures:
        return _run_fixtures(ctx, manifest, modes, select, connectors, t0, repo_root)

    it = _load("integrity-tests", "integrity_tests", repo_root)
    tests = it.build_tests(manifest, modes, dialect, select=select,
                           include_native=args.all, repo_root=repo_root)
    conn = connectors.connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        _close(conn)
    results = _get(run, "results") or []
    for result in results:
        status = _get(result, "status")
        name = _get(result, "name")
        if status == "pass":
            print("PASS " + str(name))
        elif status == "fail":
            print("FAIL {} ({} violating rows)".format(name, _get(result, "failures")))
        else:
            print("ERROR {}: {}".format(name, _get(result, "message")))
    summary = _get(run, "summary") or {}
    print("Tests: {} passed, {} failed, {} errored".format(
        _get(summary, "pass") or 0, _get(summary, "fail") or 0, _get(summary, "error") or 0))
    run_status = _get(run, "status")
    _write_run_results(ctx, "test", run_status, [_as_dict(r) for r in results], t0, repo_root)
    return 1 if run_status == "fail" else 0


def _run_fixtures(ctx, manifest, modes, select, connectors, t0, repo_root):
    cf = _load("constraint-fixtures", "constraint_fixtures", repo_root)
    project = _get(ctx, "project")
    try:
        fixtures = cf.load_fixtures(_get(ctx, "project_dir"), _get(project, "fixture_paths"),
                                    manifest)
    except cf.FixtureError as exc:
        for message in exc.messages:
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = connectors.connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, _get(ctx, "dialect"),
                              select=select, repo_root=repo_root)
    finally:
        _close(conn)
    results = _get(run, "results") or []
    for result in results:
        status = _get(result, "status")
        name = _get(result, "name")
        message = _get(result, "message")
        if status == "pass":
            print("PASS {} ({})".format(name, message))
        elif status == "fail":
            print("FAIL {}: {}".format(name, message))
        else:
            print("ERROR {}: {}".format(name, message))
    summary = _get(run, "summary") or {}
    print("Fixtures: {} passed, {} failed, {} errored".format(
        _get(summary, "pass") or 0, _get(summary, "fail") or 0, _get(summary, "error") or 0))
    run_status = _get(run, "status")
    _write_run_results(ctx, "test", run_status, [_as_dict(r) for r in results], t0, repo_root)
    return 1 if run_status == "fail" else 0


def _cmd_unlock(args, repo_root):
    cc = _load("compile-task", "compile_task", repo_root)
    de = _load("deploy-executor", "deploy_executor", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    ctx = cc.build_context(args, repo_root=repo_root)
    conn = connectors.connect(_get(ctx, "target"), repo_root=repo_root)
    try:
        count = de.release_lock(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                                _get(_get(ctx, "project"), "name"),
                                _get(_get(ctx, "target"), "target_name"),
                                repo_root=repo_root)
    finally:
        _close(conn)
    print("Released {} lock(s)".format(count))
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

def _exit_for(exc):
    names = [cls.__name__ for cls in type(exc).__mro__]
    code = next((_EXIT_CODES[n] for n in names if n in _EXIT_CODES), 1)
    print("error: " + str(exc), file=sys.stderr)
    return code


def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in _VERBS:
        print(_USAGE, file=sys.stderr)
        return 3
    verb = argv[0]
    try:
        cc = _load("compile-task", "compile_task", repo_root)
        parser = _build_parser(verb, cc)
        try:
            args = parser.parse_args(argv[1:])
        except _UsageError as exc:
            parser.print_usage(sys.stderr)
            print("{}: error: {}".format(parser.prog, exc), file=sys.stderr)
            return 3
        except _ExitRequest as exc:
            return exc.status
        if getattr(args, "preflight", False) and getattr(args, "offline", False):
            print("--preflight needs a connection; it cannot be combined with --offline",
                  file=sys.stderr)
            return 3
        return _VERBS[verb](args, repo_root)
    except Exception as exc:  # noqa: BLE001 - no exception escapes main
        return _exit_for(exc)
