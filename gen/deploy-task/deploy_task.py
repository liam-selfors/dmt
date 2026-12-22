"""Deploy task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time

_DEPENDENCIES = {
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

_EXIT_CODES = (
    ({"ConfigError", "SelectorError"}, 3),
    ({"ConnectionFailed"}, 4),
    ({"PolicyRefused", "LockHeld"}, 2),
)
_REFUSAL_ERRORS = {"PolicyRefused", "LockHeld"}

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

_SECRET_MARKERS = ("password", "passphrase", "secret", "token", "keyfile_json", "dsn")

_STEP_RESULT_FIELDS = ("index", "kind", "unique_id", "status", "message", "duration_ms", "sql")


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(current) != "gen":
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent
    return os.path.dirname(current)


def _load(name, repo_root):
    rel = os.path.join("gen", _DEPENDENCIES[name])
    base = os.path.join(repo_root, rel) if repo_root is not None else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), rel)
    package_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(package_init):
        path, locations = package_init, [os.path.dirname(package_init)]
    else:
        path, locations = os.path.join(base, name + ".py"), None
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Deps:
    def __init__(self, repo_root):
        self._repo_root = repo_root

    def __getattr__(self, name):
        module = _load(name, self._repo_root)
        setattr(self, name, module)
        return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


def _class_names(exc):
    return {cls.__name__ for cls in type(exc).__mro__}


# --------------------------------------------------------------------------
# Argument parsing
# --------------------------------------------------------------------------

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
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value <= 0:
        raise argparse.ArgumentTypeError(f"must be a positive integer: {text!r}")
    return value


def _build_parser(compile_task):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True, parser_class=_Parser)
    subs = {}
    for name in ("debug", "plan", "apply", "test", "unlock"):
        sub = verbs.add_parser(name, allow_abbrev=False)
        compile_task.add_common_arguments(sub)
        subs[name] = sub
    for name in ("plan", "apply", "test"):
        sub = subs[name]
        sub.add_argument("--select", "-s", nargs="+", action="extend", metavar="S", help=_HELP["select"])
        sub.add_argument("--exclude", nargs="+", action="extend", metavar="S", help=_HELP["exclude"])
        sub.add_argument("--sample-size", type=_positive_int, default=5, metavar="N", help=_HELP["sample_size"])
    for name in ("plan", "apply"):
        sub = subs[name]
        sub.add_argument("--state", metavar="DIR", help=_HELP["state"])
        sub.add_argument("--preflight", action="store_true", help=_HELP["preflight"])
    plan = subs["plan"]
    plan.add_argument("--offline", action="store_true", help=_HELP["offline"])
    plan.add_argument("--detailed-exitcode", action="store_true", help=_HELP["detailed_exitcode"])
    apply = subs["apply"]
    apply.add_argument("--allow-destructive", action="store_true", help=_HELP["allow_destructive"])
    apply.add_argument("--plan", metavar="FILE", help=_HELP["plan"])
    apply.add_argument("--break-lock", action="store_true", help=_HELP["break_lock"])
    apply.add_argument("--skip-convergence-check", action="store_true", help=_HELP["skip_convergence_check"])
    test = subs["test"]
    test.add_argument("--all", action="store_true", help=_HELP["all"])
    test.add_argument("--fixtures", action="store_true", help=_HELP["fixtures"])
    return parser


# --------------------------------------------------------------------------
# Run results
# --------------------------------------------------------------------------

def _build_run_results(manifest_types, command, status, results, elapsed_seconds):
    return {
        "metadata": manifest_types.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def run_results(command, status, results, elapsed_seconds):
    return _build_run_results(_load("manifest_types", None), command, status, results, elapsed_seconds)


def _save_run_results(deps, ctx, command, status, results, started):
    data = _build_run_results(deps.manifest_types, command, status, results, time.monotonic() - started)
    target_dir = _get(ctx, "target_dir")
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
        fh.write("\n")


# --------------------------------------------------------------------------
# Shared steps
# --------------------------------------------------------------------------

def _compile(ctx, deps, repo_root):
    outcome = deps.compile_task.compile_context(ctx, repo_root=repo_root)
    deps.compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    if not _get(outcome, "ok"):
        return None
    return _get(outcome, "manifest")


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults")
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _connect(ctx, deps, repo_root):
    return deps.connectors.connect(_get(ctx, "target"), repo_root=repo_root)


def _selection(args, manifest, previous, deps, repo_root):
    if args.select or args.exclude:
        return deps.selector_engine.select(
            manifest, args.select, args.exclude, previous=previous, repo_root=repo_root
        )
    return None


def _modes(manifest, select, dialect, deps):
    capabilities = _get(dialect, "capabilities")
    modes = {}
    for uid, node in _get(manifest, "nodes").items():
        if _get(node, "resource_type") == "entity" and (select is None or uid in select):
            resolved = deps.dialect_core.resolve_enforcement(node, capabilities, strict=False)
            modes[uid] = _get(resolved, "modes")
    return modes


def _introspect(conn, ctx, manifest, deps, repo_root):
    introspector = deps.catalog_introspector
    return introspector.introspect(
        conn,
        _get(ctx, "dialect"),
        introspector.schemas_for(manifest, extra=[]),
        database=_get(_get(ctx, "target"), "database"),
        repo_root=repo_root,
    )


def _compute_plan(args, ctx, manifest, conn, deps, repo_root, offline):
    target = _get(ctx, "target")
    project = _get(ctx, "project")
    dialect = _get(ctx, "dialect")
    state = deps.state_compare.load_state(args.state, repo_root=repo_root) if args.state else None
    previous = state
    if offline:
        mt = deps.manifest_types
        catalog = mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=None,
            target_name=_get(target, "target_name"),
            adapter_type=_get(target, "type"),
        )
    else:
        catalog = _introspect(conn, ctx, manifest, deps, repo_root)
        if state is None:
            previous = deps.deploy_executor.read_previous(
                conn, dialect, _audit_schema(ctx), _get(project, "name"),
                _get(target, "target_name"), repo_root=repo_root,
            )
    select = _selection(args, manifest, state, deps, repo_root)
    planner = deps.migration_planner
    try:
        plan = planner.plan(manifest, catalog, dialect, previous=previous, select=select, repo_root=repo_root)
    except planner.PlanError as exc:
        for message in _get(exc, "messages"):
            print(message, file=sys.stderr)
        return None
    return plan, catalog, select


# --------------------------------------------------------------------------
# Refusals (R-DTASK-015)
# --------------------------------------------------------------------------

def _refusals(plan, manifest, catalog, conn, dialect, deps):
    mt = deps.manifest_types
    steps = _get(plan, "steps")
    nodes = _get(manifest, "nodes")
    renamed = {_get(s, "unique_id") for s in steps if _get(s, "kind") == "rename_table"}
    tables = {mt.relation_key(n).lower(): n for n in _get(catalog, "nodes").values()}
    has_rows = {}
    refusals = []
    for step in steps:
        uid = _get(step, "unique_id")
        for reason in _get(step, "reasons"):
            if _get(reason, "kind") != "add_column" or not _get(_get(reason, "detail"), "requires_empty_table"):
                continue
            node = nodes[uid]
            name = _get(reason, "column")
            column = next(c for c in _get(node, "columns") if _get(c, "name") == name)
            if _get(column, "identity"):
                continue
            key = mt.relation_key(node)
            table_name = _get(node, "renamed_from") if uid in renamed else _get(node, "name")
            catalog_key = (key.rsplit(".", 1)[0] + "." + table_name).lower()
            if catalog_key not in has_rows:
                sql = dialect.limit_query(
                    "SELECT 1 AS dmt_row FROM " + dialect.relation(tables[catalog_key]), 1
                )
                has_rows[catalog_key] = bool(conn.query(sql))
            if has_rows[catalog_key]:
                refusals.append({
                    "code": "E501",
                    "relation_key": key,
                    "column": name,
                    "path": _get(node, "original_file_path"),
                    "message": (
                        f"Cannot add {key}.{name}: the table has rows, and the column is not "
                        "nullable and has no default. Give it a default, or add it as nullable, "
                        "fill it, and then set nullable: false."
                    ),
                })
    return refusals


def _print_refusals(refusals):
    for refusal in refusals:
        prefix = f"{refusal['path']}: " if refusal["path"] is not None else ""
        print(f"{prefix}error {refusal['code']}: {refusal['message']}", file=sys.stderr)


def _write_refused_plan(ctx, plan, refusals, deps):
    target_dir = _get(ctx, "target_dir")
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    data = {
        "metadata": deps.manifest_types.new_metadata(),
        "project_name": _get(plan, "project_name"),
        "target_name": _get(plan, "target_name"),
        "adapter_type": _get(plan, "adapter_type"),
        "refusals": refusals,
    }
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


# --------------------------------------------------------------------------
# Preflight (R-DTASK-011, R-DTASK-012)
# --------------------------------------------------------------------------

def _preflight(plan, manifest, catalog, conn, dialect, sample_size, deps, repo_root):
    mt = deps.manifest_types
    nodes = _get(manifest, "nodes")
    enforcement = _get(plan, "enforcement")
    tables = {mt.relation_key(n).lower() for n in _get(catalog, "nodes").values()}
    targets = set()
    for step in _get(plan, "steps"):
        uid = _get(step, "unique_id")
        kind = _get(step, "kind")
        reasons = _get(step, "reasons")
        if kind == "add_constraint":
            modes = enforcement[uid]
            targets.update(
                (uid, _get(r, "constraint"), False)
                for r in reasons if modes.get(_get(r, "constraint")) == "native"
            )
        elif kind == "alter_column_nullable":
            targets.update(
                (uid, _get(r, "column"), True)
                for r in reasons if _get(_get(r, "detail"), "nullable") is False
            )
        elif kind == "rebuild_table":
            targets.update((uid, name, False) for name, mode in enforcement[uid].items() if mode == "native")
            targets.update(
                (uid, _get(c, "name"), True) for c in _get(nodes[uid], "columns") if not _get(c, "nullable")
            )
    targets = {t for t in targets if mt.relation_key(nodes[t[0]]).lower() in tables}
    entities = sorted({t[0] for t in targets})
    integrity = deps.integrity_tests
    tests = integrity.build_tests(
        manifest, enforcement, dialect, select=entities, include_native=True, repo_root=repo_root
    )
    chosen = [
        t for t in tests
        if (_get(t, "unique_id"), _get(t, "constraint"), _get(t, "kind") == "not_null") in targets
    ]
    run = integrity.run_tests(chosen, conn, dialect, sample_size=sample_size)
    results = _get(run, "results")
    violated = 0
    for result in results:
        constraint = _get(result, "constraint")
        relation = mt.relation_key(nodes[_get(result, "unique_id")])
        status = _get(result, "status")
        if status == "fail":
            violated += 1
            print(f"Preflight: {_get(result, 'failures')} existing rows violate {constraint} on {relation}")
            for row in _get(result, "sample"):
                print(f"  {json.dumps(row, default=str)}")
        elif status == "error":
            print(f"Preflight: could not check {constraint} on {relation}: {_get(result, 'message')}")
    print(f"Preflight: {len(results)} constraint(s) checked, {violated} violated")
    return violated > 0


# --------------------------------------------------------------------------
# Verbs
# --------------------------------------------------------------------------

def _profiles_dir(args, project_dir):
    home = os.path.expanduser("~")
    candidates = [
        getattr(args, "profiles_dir", None),
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        os.path.join(home, ".dmt"),
        os.path.join(home, ".dbt"),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return os.path.abspath(candidate)
    return None


def _verb_debug(args, deps, repo_root):
    ctx = deps.compile_task.build_context(args, repo_root=repo_root)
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
    for key, value in _get(target, "credentials").items():
        secret = any(marker in str(key).lower() for marker in _SECRET_MARKERS)
        print(f"  {key}: {'***' if secret else value}")
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = _connect(ctx, deps, repo_root)
        conn.query(sql)
    except Exception as exc:
        print(f"Connection test: FAILED {exc}")
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _verb_plan(args, deps, repo_root):
    ctx = deps.compile_task.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, deps, repo_root)
    if manifest is None:
        return 1
    dialect = _get(ctx, "dialect")
    planner = deps.migration_planner
    conn = None if args.offline else _connect(ctx, deps, repo_root)
    try:
        computed = _compute_plan(args, ctx, manifest, conn, deps, repo_root, args.offline)
        if computed is None:
            return 1
        plan, catalog, _select = computed
        if not args.offline:
            refusals = _refusals(plan, manifest, catalog, conn, dialect, deps)
            if refusals:
                _print_refusals(refusals)
                _write_refused_plan(ctx, plan, refusals, deps)
                return 2
        planner.write_plan(plan, _get(ctx, "target_dir"))
        text = planner.render_sql(plan)
        if text:
            print(text)
        for warning in _get(plan, "warnings"):
            print(f"Warning: {warning}")
        steps = _get(plan, "steps")
        if steps:
            summary = _get(plan, "summary")
            print(
                f"Plan: {_get(summary, 'additive')} to add, {_get(summary, 'safe')} safe, "
                f"{_get(summary, 'destructive')} destructive"
            )
        else:
            print("No changes.")
        if args.preflight and _preflight(
            plan, manifest, catalog, conn, dialect, args.sample_size, deps, repo_root
        ):
            return 1
        return 2 if args.detailed_exitcode and steps else 0
    finally:
        if conn is not None:
            conn.close()


def _group_status(statuses):
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _verb_apply(args, deps, repo_root):
    started = time.monotonic()
    ctx = deps.compile_task.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, deps, repo_root)
    if manifest is None:
        return 1

    def refused():
        _save_run_results(deps, ctx, "apply", "refused", [], started)
        return 2

    if args.plan:
        with open(args.plan, encoding="utf-8") as fh:
            saved_data = json.load(fh)
        if "refusals" in saved_data:
            _print_refusals(saved_data["refusals"])
            return refused()
    dialect = _get(ctx, "dialect")
    project = _get(ctx, "project")
    planner = deps.migration_planner
    conn = _connect(ctx, deps, repo_root)
    try:
        computed = _compute_plan(args, ctx, manifest, conn, deps, repo_root, False)
        if computed is None:
            return 1
        plan, catalog, select = computed
        refusals = _refusals(plan, manifest, catalog, conn, dialect, deps)
        if refusals:
            _print_refusals(refusals)
            return refused()
        if args.plan:
            saved = planner.read_plan(args.plan)
            if [_get(s, "sql") for s in _get(saved, "steps")] != [_get(s, "sql") for s in _get(plan, "steps")]:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                return refused()
            plan = saved
        if args.preflight and _preflight(
            plan, manifest, catalog, conn, dialect, args.sample_size, deps, repo_root
        ):
            print(
                "Apply refused: existing rows violate constraints the plan would enforce",
                file=sys.stderr,
            )
            return refused()
        try:
            result = deps.deploy_executor.apply(
                plan, conn, dialect,
                manifest=manifest,
                audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_get(project, "on_apply_start"),
                hooks_end=_get(project, "on_apply_end"),
                break_lock=args.break_lock,
                repo_root=repo_root,
            )
        except Exception as exc:
            if _class_names(exc) & _REFUSAL_ERRORS:
                refused()
            raise
        step_results = _get(result, "steps")
        status_by_index = {_get(r, "index"): _get(r, "status") for r in step_results}
        steps = _get(plan, "steps")
        groups = planner.group_steps(steps)
        group_statuses = []
        for group in groups:
            status = _group_status([status_by_index[_get(s, "index")] for s in _get(group, "steps")])
            group_statuses.append(status)
            print(f"{_get(group, 'label')} {status} {_get(group, 'description')}")
        results = [{field: _get(r, field) for field in _STEP_RESULT_FIELDS} for r in step_results]
        status = _get(result, "status")
        if status == "error":
            failed = next(r for r in step_results if _get(r, "status") == "error")
            print(f"Apply failed at step {_get(failed, 'index')}: {_get(failed, 'message')}")
            final, code = "error", 1
        elif status == "partial":
            validations = [
                s for g, s in zip(groups, group_statuses)
                if _get(_get(g, "steps")[0], "phase") == "validate"
            ]
            failures = sum(1 for s in validations if s != "success")
            print(
                f"Apply partly complete: {failures} of {len(validations)} constraint validation(s) "
                "failed; those constraints are in place but existing rows were not checked"
            )
            final, code = "partial", 1
        else:
            print(f"Apply complete: {len(groups)} change(s)")
            final, code = "success", 0
            if steps and not args.skip_convergence_check:
                fresh_catalog = _introspect(conn, ctx, manifest, deps, repo_root)
                fresh = planner.plan(
                    manifest, fresh_catalog, dialect, previous=manifest, select=select, repo_root=repo_root
                )
                left = planner.group_steps(_get(fresh, "steps"))
                if left:
                    print(f"Apply did not converge: a fresh plan still has {len(left)} change(s):")
                    for group in left:
                        print(f"  {_get(group, 'label')} {_get(group, 'description')}")
                    final, code = "not_converged", 1
                else:
                    print("Converged: a fresh plan has no changes.")
        _save_run_results(deps, ctx, "apply", final, results, started)
        return code
    finally:
        conn.close()


def _run_fixtures(ctx, manifest, modes, select, deps, repo_root, started):
    fixtures_mod = deps.constraint_fixtures
    try:
        fixtures = fixtures_mod.load_fixtures(
            _get(ctx, "project_dir"), _get(_get(ctx, "project"), "fixture_paths"), manifest
        )
    except fixtures_mod.FixtureError as exc:
        for message in _get(exc, "messages"):
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _connect(ctx, deps, repo_root)
    try:
        run = fixtures_mod.run_fixtures(
            fixtures, manifest, modes, conn, _get(ctx, "dialect"), select=select, repo_root=repo_root
        )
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
    print(
        f"Fixtures: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
        f"{_get(summary, 'error')} errored"
    )
    run_status = _get(run, "status")
    _save_run_results(deps, ctx, "test", run_status, [_as_dict(r) for r in results], started)
    return 1 if run_status == "fail" else 0


def _verb_test(args, deps, repo_root):
    started = time.monotonic()
    ctx = deps.compile_task.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, deps, repo_root)
    if manifest is None:
        return 1
    dialect = _get(ctx, "dialect")
    select = _selection(args, manifest, None, deps, repo_root)
    modes = _modes(manifest, select, dialect, deps)
    if args.fixtures:
        return _run_fixtures(ctx, manifest, modes, select, deps, repo_root, started)
    integrity = deps.integrity_tests
    conn = _connect(ctx, deps, repo_root)
    try:
        tests = integrity.build_tests(
            manifest, modes, dialect, select=select, include_native=args.all, repo_root=repo_root
        )
        run = integrity.run_tests(tests, conn, dialect, sample_size=args.sample_size)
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
    print(
        f"Tests: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
        f"{_get(summary, 'error')} errored"
    )
    run_status = _get(run, "status")
    _save_run_results(deps, ctx, "test", run_status, [_as_dict(r) for r in results], started)
    return 1 if run_status == "fail" else 0


def _verb_unlock(args, deps, repo_root):
    ctx = deps.compile_task.build_context(args, repo_root=repo_root)
    conn = _connect(ctx, deps, repo_root)
    try:
        released = deps.deploy_executor.release_lock(
            conn,
            _get(ctx, "dialect"),
            _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"),
            _get(_get(ctx, "target"), "target_name"),
            repo_root=repo_root,
        )
    finally:
        conn.close()
    print(f"Released {released} lock(s)")
    return 0


_VERBS = {
    "debug": _verb_debug,
    "plan": _verb_plan,
    "apply": _verb_apply,
    "test": _verb_test,
    "unlock": _verb_unlock,
}


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def _exit_code(exc):
    names = _class_names(exc)
    for group, code in _EXIT_CODES:
        if names & group:
            return code
    return 1


def main(argv, *, repo_root=None):
    try:
        deps = _Deps(repo_root)
        parser = _build_parser(deps.compile_task)
        try:
            args = parser.parse_args(list(argv))
        except _ParserExit as exit_:
            return exit_.status
        if getattr(args, "offline", False) and args.preflight:
            print("--preflight needs a connection; it cannot be combined with --offline", file=sys.stderr)
            return 3
        return _VERBS[args.verb](args, deps, repo_root)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return _exit_code(exc)
