"""deploy-task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""
import argparse
import dataclasses
import importlib.util
import json
import os
import re
import sys
import time

_DEPS = {
    "ct": ("compile-task", "compile_task"),
    "ci": ("catalog-introspector", "catalog_introspector"),
    "cn": ("connectors", "connectors"),
    "cf": ("constraint-fixtures", "constraint_fixtures"),
    "de": ("deploy-executor", "deploy_executor"),
    "dc": ("dialect-core", "dialect_core"),
    "it": ("integrity-tests", "integrity_tests"),
    "mt": ("manifest-types", "manifest_types"),
    "mp": ("migration-planner", "migration_planner"),
    "se": ("selector-engine", "selector_engine"),
    "sc": ("state-compare", "state_compare"),
}

_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]"

_SECRET_PARTS = ("password", "passphrase", "secret", "token", "keyfile_json", "private_key", "dsn")

_BLOCKING_KINDS = (
    "rebuild_table", "rename_table", "rename_column", "drop_column",
    "alter_column_type", "alter_column_nullable",
)


# ---------------------------------------------------------------- loading

def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen" and os.path.dirname(here) != here:
        here = os.path.dirname(here)
    return os.path.dirname(here)


def _load(slug, name, repo_root):
    base = os.path.join(repo_root or "", "gen", slug)
    if not (repo_root and os.path.isdir(base)):
        base = os.path.join(_tool_root(), "gen", slug)
    package = os.path.join(base, name, "__init__.py")
    path = package if os.path.isfile(package) else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == os.path.realpath(path):
        return existing
    locations = [os.path.dirname(path)] if path == package else None
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Deps:
    def __init__(self, repo_root):
        self.repo_root = repo_root

    def __getattr__(self, attr):
        slug, name = _DEPS[attr]
        module = _load(slug, name, self.repo_root)
        setattr(self, attr, module)
        return module


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(obj):
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    return dict(obj)


# ---------------------------------------------------------------- arguments

def _positive_int(text):
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return int(text)


_SELECT = (("--select", "-s"), dict(nargs="+", action="append", metavar="S",
                                    help="Include the entities these selectors match (repeatable)"))
_EXCLUDE = (("--exclude",), dict(nargs="+", action="append", metavar="S",
                                 help="Leave out the entities these selectors match (repeatable)"))
_STATE = (("--state",), dict(metavar="DIR",
                             help="Read the previous manifest from DIR/manifest.json instead of the audit table"))
_OFFLINE = (("--offline",), dict(action="store_true",
                                 help="Plan against an empty catalog without connecting"))
_DETAILED = (("--detailed-exitcode",), dict(action="store_true",
                                            help="Exit 2 when the plan has changes and 0 when it has none (1 still means an error)"))
_PREFLIGHT = (("--preflight",), dict(action="store_true",
                                     help="Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do"))
_SKIP_CONV = (("--skip-convergence-check",), dict(action="store_true",
                                                  help="Do not re-plan after a successful apply to confirm nothing is left to change"))
_ALLOW_DESTRUCTIVE = (("--allow-destructive",), dict(action="store_true",
                                                     help="Allow steps that drop or rebuild objects or narrow types"))
_PLAN_FILE = (("--plan",), dict(metavar="FILE",
                                help="Apply this saved plan.json, refused when it is stale"))
_BREAK_LOCK = (("--break-lock",), dict(action="store_true",
                                       help="Release a stale deploy lock before applying"))
_ALL = (("--all",), dict(action="store_true",
                         help="Also test constraints the target enforces natively, and NOT NULL columns"))
_SAMPLE = (("--sample-size",), dict(type=_positive_int, metavar="N",
                                    help="Violating rows to report per failing test (default: 5)"))
_FIXTURES = (("--fixtures",), dict(action="store_true",
                                   help="Run the project's constraint fixtures instead of the integrity tests"))

_OPTIONS = {
    "debug": [],
    "plan": [_SELECT, _EXCLUDE, _STATE, _OFFLINE, _DETAILED, _PREFLIGHT, _SAMPLE],
    "apply": [_SELECT, _EXCLUDE, _STATE, _ALLOW_DESTRUCTIVE, _PLAN_FILE, _BREAK_LOCK,
              _PREFLIGHT, _SAMPLE, _SKIP_CONV],
    "test": [_SELECT, _EXCLUDE, _ALL, _SAMPLE, _FIXTURES],
    "unlock": [],
}


def _parser(verb, d):
    parser = argparse.ArgumentParser(prog="dmt " + verb, allow_abbrev=False)
    d.ct.add_common_arguments(parser)
    for flags, kwargs in _OPTIONS[verb]:
        parser.add_argument(*flags, **kwargs)
    return parser


def _flat(groups):
    return [value for group in groups for value in group] if groups else None


# ---------------------------------------------------------------- main

def main(argv, *, repo_root=None):
    d = _Deps(repo_root)
    argv = list(argv)
    if not argv or argv[0] not in _VERBS:
        print(_USAGE, file=sys.stderr)
        return 3
    verb = argv[0]
    try:
        try:
            args = _parser(verb, d).parse_args(argv[1:])
        except SystemExit as exc:
            return 0 if exc.code == 0 else 3
        if getattr(args, "preflight", False) and getattr(args, "offline", False):
            print("--preflight needs a connection; it cannot be combined with --offline", file=sys.stderr)
            return 3
        args.select = _flat(getattr(args, "select", None))
        args.exclude = _flat(getattr(args, "exclude", None))
        return _VERBS[verb](args, d)
    except Exception as exc:
        names = {cls.__name__ for cls in type(exc).__mro__}
        print(f"error: {exc}", file=sys.stderr)
        if names & {"ConfigError", "SelectorError"}:
            return 3
        if "ConnectionFailed" in names:
            return 4
        if names & {"PolicyRefused", "LockHeld"}:
            return 2
        return 1


# ---------------------------------------------------------------- run results

def _run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)
    return {"metadata": mt.new_metadata(), "command": command, "status": status,
            "elapsed_seconds": elapsed_seconds, "results": results}


def run_results(command, status, results, elapsed_seconds):
    return _run_results(command, status, results, elapsed_seconds, None)


def _write_json(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, indent=2, default=str)
        handle.write("\n")


def _write_run_results(d, target_dir, command, status, results, start):
    doc = _run_results(command, status, results, time.monotonic() - start, d.repo_root)
    _write_json(os.path.join(target_dir, "run_results.json"), doc)


# ---------------------------------------------------------------- shared steps

def _compile(d, ctx):
    outcome = d.ct.compile_context(ctx, repo_root=d.repo_root)
    if not _g(outcome, "ok"):
        d.ct.print_diagnostics(_g(outcome, "diagnostics"), sys.stderr)
        return None
    return _g(outcome, "manifest")


def _has_entities(manifest):
    return any(_g(n, "resource_type") == "entity" for n in _g(manifest, "nodes").values())


def _no_entities(ctx):
    schema = _g(_g(ctx, "target"), "schema")
    print("error: the project has no entities to plan. To start from an existing database, "
          f"run dmt import warehouse --schema {schema} --out models; otherwise add a model file",
          file=sys.stderr)


def _selection(args, manifest, d):
    if not (args.select or args.exclude):
        return None
    previous = None
    state = getattr(args, "state", None)
    if state:
        previous = d.sc.load_state(state, repo_root=d.repo_root)
    return d.se.select(manifest, args.select, args.exclude, previous=previous, repo_root=d.repo_root)


def _audit_schema(ctx):
    defaults = _g(_g(ctx, "project"), "defaults") or {}
    return _g(defaults, "audit_schema") or _g(_g(ctx, "target"), "schema")


def _connect(d, ctx):
    return d.cn.connect(_g(ctx, "target"), repo_root=d.repo_root)


def _introspect(d, ctx, manifest, conn):
    return d.ci.introspect(conn, _g(ctx, "dialect"), d.ci.schemas_for(manifest, extra=[]),
                           database=_g(_g(ctx, "target"), "database"), repo_root=d.repo_root)


def _compute(d, ctx, manifest, select, args, conn):
    dialect = _g(ctx, "dialect")
    if conn is None:
        catalog = d.mt.Manifest()
    else:
        catalog = _introspect(d, ctx, manifest, conn)
    previous = None
    state = getattr(args, "state", None)
    if state:
        previous = d.sc.load_state(state, repo_root=d.repo_root)
    elif conn is not None:
        previous = d.de.read_previous(conn, dialect, _audit_schema(ctx),
                                      _g(_g(ctx, "project"), "name"),
                                      _g(_g(ctx, "target"), "target_name"),
                                      repo_root=d.repo_root)
    plan = d.mp.plan(manifest, catalog, dialect, previous=previous, select=select, repo_root=d.repo_root)
    return plan, catalog


def _print_plan_error(exc):
    for message in _g(exc, "messages"):
        print(message, file=sys.stderr)


def _plan_line(d, plan):
    steps = _g(plan, "steps")
    if not steps:
        return "No changes."
    summary = _g(plan, "summary")
    line = (f"Plan: {_g(summary, 'additive')} to add, {_g(summary, 'safe')} safe, "
            f"{_g(summary, 'destructive')} destructive")
    refusable = sum(1 for g in d.mp.group_steps(steps)
                    if any(_g(s, "can_be_refused") for s in _g(g, "steps")))
    if refusable:
        line += f" ({refusable} can be refused by existing rows)"
    return line


# ---------------------------------------------------------------- refusals

def _column(node, name):
    return next((c for c in _g(node, "columns") or [] if _g(c, "name") == name), None)


def _renames(steps):
    renames = {}
    for step in steps:
        for reason in _g(step, "reasons") or []:
            if _g(reason, "kind") == "rename_table":
                renames[_g(step, "unique_id")] = _g(_g(reason, "detail") or {}, "from")
    return renames


def _catalog_node(d, uid, nodes, by_key, renames):
    node = nodes.get(uid)
    key = d.mt.relation_key(node)
    old = renames.get(uid)
    if old:
        key = key[: len(key) - len(_g(node, "name"))] + old
    return by_key.get(key.lower())


def _empty_table_refusals(d, plan, manifest, catalog, dialect, conn):
    steps = _g(plan, "steps")
    nodes = _g(manifest, "nodes")
    by_key = {d.mt.relation_key(n).lower(): n for n in _g(catalog, "nodes").values()}
    renames = _renames(steps)
    refusals, seen, has_rows = [], set(), {}
    for step in steps:
        uid = _g(step, "unique_id")
        for reason in _g(step, "reasons") or []:
            if _g(reason, "kind") != "add_column" or not _g(_g(reason, "detail") or {}, "requires_empty_table"):
                continue
            node = nodes[uid]
            column = _g(reason, "column")
            if _g(_column(node, column), "identity") or (uid, column) in seen:
                continue
            seen.add((uid, column))
            table = _catalog_node(d, uid, nodes, by_key, renames)
            key = _g(table, "unique_id")
            if key not in has_rows:
                sql = dialect.limit_query(f"SELECT 1 AS dmt_row FROM {dialect.relation(table)}", 1)
                has_rows[key] = bool(conn.query(sql))
            if has_rows[key]:
                rk = d.mt.relation_key(node)
                refusals.append({
                    "code": "E501", "relation_key": rk, "column": column,
                    "path": _g(node, "original_file_path"),
                    "message": (f"Cannot add {rk}.{column}: the table has rows, and the column is not "
                                "nullable and has no default. Give it a default, or add it as nullable, "
                                "fill it, and then set nullable: false."),
                })
    return refusals


def _fk_name(desired, cat_fk, ref_uid):
    columns = [c.lower() for c in _g(cat_fk, "columns")]
    for fk in _g(desired, "foreign_keys") or []:
        if [c.lower() for c in _g(fk, "columns")] == columns and _g(fk, "ref_unique_id") == ref_uid:
            return _g(fk, "name")
    return _g(cat_fk, "name")


def _fk_refusals(d, plan, manifest, catalog, dialect):
    if not _g(_g(dialect, "capabilities"), "index_blocks_alter"):
        return []
    steps = _g(plan, "steps")
    nodes = _g(manifest, "nodes")
    cnodes = _g(catalog, "nodes")
    by_key = {d.mt.relation_key(n).lower(): n for n in cnodes.values()}
    desired_by_key = {d.mt.relation_key(n).lower(): n for n in nodes.values()
                      if _g(n, "resource_type") == "entity"}
    renames = _renames(steps)
    dropped = {_g(s, "unique_id") for s in steps if _g(s, "kind") == "drop_table"}
    refusals, seen = [], set()
    for step in steps:
        uid = _g(step, "unique_id")
        step_kind = _g(step, "kind")
        for reason in _g(step, "reasons") or []:
            kind = "rebuild_table" if step_kind == "rebuild_table" else _g(reason, "kind")
            column = None if kind == "rebuild_table" else _g(reason, "column")
            node = nodes.get(uid)
            table = _catalog_node(d, uid, nodes, by_key, renames) if node is not None else None
            tuid = _g(table, "unique_id")
            rk = d.mt.relation_key(node) if node is not None else None
            path = _g(node, "original_file_path")
            if kind in _BLOCKING_KINDS or (kind == "add_column" and not _g(_column(node, column), "nullable", True)):
                for other in cnodes.values():
                    ouid = _g(other, "unique_id")
                    if ouid == tuid or ouid in dropped:
                        continue
                    for fk in _g(other, "foreign_keys") or []:
                        if _g(fk, "ref_unique_id") != tuid:
                            continue
                        key = ("ref", rk, ouid, _g(fk, "name"))
                        if key in seen:
                            continue
                        seen.add(key)
                        desired = desired_by_key.get(d.mt.relation_key(other).lower())
                        referencing = desired or other
                        ref_rk = d.mt.relation_key(referencing)
                        name = _fk_name(desired, fk, uid)
                        refusals.append({
                            "code": "E502", "relation_key": rk, "column": column, "path": path,
                            "message": (f"Cannot change {rk}: the foreign key {name} of {ref_rk} depends on it, "
                                        "and DuckDB can't alter or rebuild a table that a foreign key depends on. "
                                        "Set that key's enforcement to test (or remove it from the model), run "
                                        f"dmt apply --select {_g(referencing, 'name')} to rebuild {ref_rk} without it, "
                                        "then plan again."),
                        })
            if kind == "drop_column":
                for fk in _g(table, "foreign_keys") or []:
                    ref = _g(fk, "ref_unique_id")
                    if ref == tuid:
                        continue
                    key = ("own", rk, _g(fk, "name"))
                    if key in seen:
                        continue
                    seen.add(key)
                    ref_desired = desired_by_key.get(ref[len("table."):].lower())
                    name = _fk_name(node, fk, _g(ref_desired, "unique_id"))
                    refusals.append({
                        "code": "E502", "relation_key": rk, "column": column, "path": path,
                        "message": (f"Cannot drop {rk}.{column}: the table's foreign key {name} depends on it, "
                                    "and DuckDB can't drop a column of a table that holds a foreign key. "
                                    "Set that key's enforcement to test (or remove it from the model) and plan "
                                    f"again: {rk} is then rebuilt without the key, and the column dropped with it."),
                    })
    return refusals


def _refusals(d, plan, manifest, catalog, ctx, conn):
    dialect = _g(ctx, "dialect")
    _aligned_manifest, aligned_dialect = d.dc.align_names(manifest, catalog, dialect)
    return (_empty_table_refusals(d, plan, manifest, catalog, aligned_dialect, conn)
            + _fk_refusals(d, plan, manifest, catalog, dialect))


def _print_refusals(refusals):
    for refusal in refusals:
        prefix = f"{refusal['path']}: " if refusal["path"] is not None else ""
        print(f"{prefix}error {refusal['code']}: {refusal['message']}", file=sys.stderr)


def _write_refused_plan(d, plan, refusals, target_dir):
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    doc = {"metadata": d.mt.new_metadata(),
           "project_name": _g(plan, "project_name"),
           "target_name": _g(plan, "target_name"),
           "adapter_type": _g(plan, "adapter_type"),
           "refusals": refusals}
    _write_json(os.path.join(target_dir, "plan.json"), doc)


# ---------------------------------------------------------------- preflight

def _preflight(d, plan, manifest, catalog, dialect, conn, args):
    enforcement = _g(plan, "enforcement") or {}
    nodes = _g(manifest, "nodes")
    constraints, columns = set(), set()
    for step in _g(plan, "steps"):
        uid = _g(step, "unique_id")
        kind = _g(step, "kind")
        modes = enforcement.get(uid) or {}
        reasons = _g(step, "reasons") or []
        if kind == "add_constraint":
            constraints.update((uid, _g(r, "constraint").lower()) for r in reasons
                               if modes.get(_g(r, "constraint")) == "native")
        elif kind == "alter_column_nullable":
            columns.update((uid, _g(r, "column").lower()) for r in reasons
                           if _g(_g(r, "detail") or {}, "nullable") is False)
        elif kind == "rebuild_table":
            constraints.update((uid, name.lower()) for name, mode in modes.items() if mode == "native")
            columns.update((uid, _g(c, "name").lower()) for c in _g(nodes[uid], "columns")
                           if not _g(c, "nullable"))
    tables = {d.mt.relation_key(n).lower() for n in _g(catalog, "nodes").values()}
    entities = sorted({uid for uid, _ in constraints | columns
                       if d.mt.relation_key(nodes[uid]).lower() in tables})
    aligned_manifest, aligned_dialect = d.dc.align_names(manifest, catalog, dialect)
    tests = d.it.build_tests(aligned_manifest, enforcement, aligned_dialect, select=entities,
                             include_native=True, repo_root=d.repo_root)
    chosen = [t for t in tests
              if (_g(t, "unique_id"), (_g(t, "constraint") or "").lower())
              in (columns if _g(t, "kind") == "not_null" else constraints)]
    run = d.it.run_tests(chosen, conn, aligned_dialect, sample_size=args.sample_size or 5)
    violated = 0
    for result in _g(run, "results"):
        rk = d.mt.relation_key(nodes[_g(result, "unique_id")])
        constraint = _g(result, "constraint")
        status = _g(result, "status")
        if status == "fail":
            violated += 1
            failures = _g(result, "failures")
            noun = "existing row violates" if failures == 1 else "existing rows violate"
            print(f"Preflight: {failures} {noun} {constraint} on {rk}")
            for row in _g(result, "sample") or []:
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print(f"Preflight: could not check {constraint} on {rk}: {_g(result, 'message')}")
    print(f"Preflight: {len(chosen)} constraint(s) checked, {violated} violated")
    return violated > 0


# ---------------------------------------------------------------- hints

def _sql_name(name, placeholder, dialect):
    if not name:
        return placeholder
    if dialect.fold_identifier(name) != name:
        return '"' + name.replace('"', '""') + '"'
    return dialect.quote_identifier(name)


def _privilege_hint(message, dialect, target):
    role = _sql_name(_g(_g(target, "credentials") or {}, "user"), "<role>", dialect)
    if "permission denied for database" in message.lower():
        database = _sql_name(_g(target, "database"), "<database>", dialect)
        return (f"the role needs the CREATE right on database {database} to create a schema: an "
                f"administrator can run GRANT CREATE ON DATABASE {database} TO {role}, or create the "
                "schema first, after which dmt leaves it alone")
    match = re.search(r'permission denied for schema ("(?:[^"]|"")*"|\S+)', message, re.IGNORECASE)
    if match:
        name = match.group(1)
        if name.startswith('"'):
            name = name[1:-1].replace('""', '"')
        schema = _sql_name(name, "<schema>", dialect)
        return (f"the role needs CREATE and USAGE on schema {schema}: an administrator can run "
                f"GRANT CREATE, USAGE ON SCHEMA {schema} TO {role}")
    return None


def _escape_template(line):
    return re.sub(r"\{[{%#]", lambda m: "{{ '" + m.group(0) + "' }}", line)


def _default_hint(group):
    for step in _g(group, "steps"):
        for reason in _g(step, "reasons") or []:
            detail = _g(reason, "detail") or {}
            if (_g(reason, "kind") == "alter_column_default" and _g(detail, "sql") is True
                    and _g(detail, "from") is not None):
                line = ("    write in the model: default: {sql: "
                        + json.dumps(_g(detail, "from"), ensure_ascii=False) + "}")
                return _escape_template(line)
    return None


def _group_status(statuses):
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


# ---------------------------------------------------------------- verbs

def _profiles_dir(args, project_dir):
    given = getattr(args, "profiles_dir", None)
    if given:
        return os.path.abspath(given)
    candidates = [os.environ.get("DMT_PROFILES_DIR"), project_dir,
                  os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return os.path.abspath(candidate)
    return None


def _debug(args, d):
    ctx = d.ct.build_context(args, repo_root=d.repo_root)
    project = _g(ctx, "project")
    target = _g(ctx, "target")
    print(f"dmt version: {d.mt.dmt_version()}")
    print(f"project: {_g(project, 'name')}")
    print(f"project directory: {_g(ctx, 'project_dir')}")
    print(f"profiles directory: {_profiles_dir(args, _g(ctx, 'project_dir'))}")
    print(f"profile: {_g(target, 'profile_name')}")
    print(f"target: {_g(target, 'target_name')}")
    print(f"  type: {_g(target, 'type')}")
    print(f"  schema: {_g(target, 'schema')}")
    print(f"  database: {_g(target, 'database')}")
    print("  credentials:")
    for key, value in (_g(target, "credentials") or {}).items():
        secret = any(part in key.lower() for part in _SECRET_PARTS)
        print(f"    {key}: {'***' if secret else value}")
    sql = "SELECT 1 FROM DUAL" if _g(target, "type") == "oracle" else "SELECT 1"
    try:
        conn = _connect(d, ctx)
        try:
            conn.query(sql)
        finally:
            conn.close()
    except Exception as exc:
        print(f"Connection test: FAILED {exc}")
        return 4
    print("Connection test: OK")
    return 0


def _plan(args, d):
    ctx = d.ct.build_context(args, repo_root=d.repo_root)
    manifest = _compile(d, ctx)
    if manifest is None:
        return 1
    if not _has_entities(manifest):
        _no_entities(ctx)
        return 1
    select = _selection(args, manifest, d)
    if args.offline:
        return _plan_with(args, d, ctx, manifest, select, None)
    conn = _connect(d, ctx)
    try:
        return _plan_with(args, d, ctx, manifest, select, conn)
    finally:
        conn.close()


def _plan_with(args, d, ctx, manifest, select, conn):
    target_dir = _g(ctx, "target_dir")
    try:
        plan, catalog = _compute(d, ctx, manifest, select, args, conn)
    except d.mp.PlanError as exc:
        _print_plan_error(exc)
        return 1
    if conn is not None:
        refusals = _refusals(d, plan, manifest, catalog, ctx, conn)
        if refusals:
            _print_refusals(refusals)
            _write_refused_plan(d, plan, refusals, target_dir)
            return 2
    d.mp.write_plan(plan, target_dir)
    sql = d.mp.render_sql(plan).rstrip("\n")
    if sql:
        print(sql)
    for warning in _g(plan, "warnings") or []:
        print(f"Warning: {warning}")
    print(_plan_line(d, plan))
    if args.preflight and _preflight(d, plan, manifest, catalog, _g(ctx, "dialect"), conn, args):
        return 1
    return 2 if args.detailed_exitcode and _g(plan, "steps") else 0


def _apply(args, d):
    start = time.monotonic()
    ctx = d.ct.build_context(args, repo_root=d.repo_root)
    manifest = _compile(d, ctx)
    if manifest is None:
        return 1
    if not _has_entities(manifest):
        _no_entities(ctx)
        return 1
    select = _selection(args, manifest, d)
    if args.plan:
        with open(args.plan, encoding="utf-8") as handle:
            saved_doc = json.load(handle)
        if "refusals" in saved_doc:
            _print_refusals(saved_doc["refusals"])
            _write_run_results(d, _g(ctx, "target_dir"), "apply", "refused", [], start)
            return 2
    conn = _connect(d, ctx)
    try:
        return _apply_with(args, d, ctx, manifest, select, conn, start)
    finally:
        conn.close()


def _apply_with(args, d, ctx, manifest, select, conn, start):
    dialect = _g(ctx, "dialect")
    target = _g(ctx, "target")
    project = _g(ctx, "project")
    target_dir = _g(ctx, "target_dir")

    def refused():
        _write_run_results(d, target_dir, "apply", "refused", [], start)
        return 2

    try:
        fresh, catalog = _compute(d, ctx, manifest, select, args, conn)
    except d.mp.PlanError as exc:
        _print_plan_error(exc)
        return 1
    refusals = _refusals(d, fresh, manifest, catalog, ctx, conn)
    if refusals:
        _print_refusals(refusals)
        return refused()
    plan = fresh
    if args.plan:
        plan = d.mp.read_plan(args.plan)
        if [_g(s, "sql") for s in _g(plan, "steps")] != [_g(s, "sql") for s in _g(fresh, "steps")]:
            print("plan is stale: re-run dmt plan", file=sys.stderr)
            return refused()
    if args.preflight and _preflight(d, plan, manifest, catalog, dialect, conn, args):
        print("Apply refused: existing rows violate constraints the plan would enforce", file=sys.stderr)
        return refused()
    try:
        result = d.de.apply(plan, conn, dialect, manifest=manifest, audit_schema=_audit_schema(ctx),
                            allow_destructive=args.allow_destructive,
                            hooks_start=_g(project, "on_apply_start"),
                            hooks_end=_g(project, "on_apply_end"),
                            break_lock=args.break_lock, repo_root=d.repo_root)
    except (d.de.PolicyRefused, d.de.LockHeld) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return refused()
    except Exception as exc:
        hint = _privilege_hint(str(exc), dialect, target)
        if hint:
            print(hint)
        raise

    steps = _g(plan, "steps")
    results = _g(result, "steps") or []
    by_index = {_g(r, "index"): r for r in results}
    groups = d.mp.group_steps(steps)
    statuses = []
    for group in groups:
        status = _group_status([_g(by_index.get(_g(s, "index")), "status", "skipped")
                                for s in _g(group, "steps")])
        statuses.append(status)
        print(f"{_g(group, 'label')} {status} {_g(group, 'description')}")

    status = _g(result, "status")
    if status == "success":
        print(f"Apply complete: {len(groups)} change(s)")
    elif status == "partial":
        validate = [s for g, s in zip(groups, statuses) if _g(_g(g, "steps")[0], "phase") == "validate"]
        failed = [s for s in validate if s != "success"]
        print(f"Apply partly complete: {len(failed)} of {len(validate)} constraint validation(s) failed; "
              "those constraints are in place but existing rows were not checked")
    else:
        failed = next(r for r in results if _g(r, "status") == "error")
        index = _g(failed, "index")
        message = _g(failed, "message") or ""
        print(f"Apply failed at step {index}: {message}")
        lowered = message.lower()
        if (_g(failed, "kind") == "create_extension" and "permission denied" in lowered
                and "permission denied for database" not in lowered):
            step = next(s for s in steps if _g(s, "index") == index)
            name = _g(step, "description").split()[2]
            print(f"could not create extension {name}: the role needs the right to create it, or an "
                  f"administrator can run CREATE EXTENSION {name} first, after which dmt leaves it alone")
        hint = _privilege_hint(message, dialect, target)
        if hint:
            print(hint)

    run_status = status
    if status == "success" and steps and not args.skip_convergence_check:
        if not _converge(args, d, ctx, manifest, select, conn):
            run_status = "not_converged"
    rows = [{"index": _g(r, "index"), "kind": _g(r, "kind"), "unique_id": _g(r, "unique_id"),
             "status": _g(r, "status"), "message": _g(r, "message"),
             "duration_ms": _g(r, "duration_ms"), "sql": _g(r, "sql")} for r in results]
    _write_run_results(d, target_dir, "apply", run_status, rows, start)
    return 0 if run_status == "success" else 1


def _converge(args, d, ctx, manifest, select, conn):
    catalog = _introspect(d, ctx, manifest, conn)
    fresh = d.mp.plan(manifest, catalog, _g(ctx, "dialect"), previous=manifest, select=select,
                      repo_root=d.repo_root)
    scope = " for the selected entities" if (args.select or args.exclude) else ""
    steps = _g(fresh, "steps")
    if steps:
        groups = d.mp.group_steps(steps)
        print(f"Apply did not converge: a fresh plan{scope} still has {len(groups)} change(s):")
        for group in groups:
            print(f"  {_g(group, 'label')} {_g(group, 'description')}")
            hint = _default_hint(group)
            if hint:
                print(hint)
        return False
    print(f"Converged: a fresh plan{scope} has no changes.")
    return True


def _modes(d, manifest, select, dialect):
    capabilities = _g(dialect, "capabilities")
    return {uid: _g(d.dc.resolve_enforcement(node, capabilities, strict=False), "modes")
            for uid, node in _g(manifest, "nodes").items()
            if _g(node, "resource_type") == "entity" and (select is None or uid in select)}


def _test(args, d):
    start = time.monotonic()
    ctx = d.ct.build_context(args, repo_root=d.repo_root)
    manifest = _compile(d, ctx)
    if manifest is None:
        return 1
    select = _selection(args, manifest, d)
    if args.fixtures:
        return _fixtures(d, ctx, manifest, select, start)
    dialect = _g(ctx, "dialect")
    conn = _connect(d, ctx)
    try:
        catalog = _introspect(d, ctx, manifest, conn)
        aligned_manifest, aligned_dialect = d.dc.align_names(manifest, catalog, dialect)
        modes = _modes(d, aligned_manifest, select, aligned_dialect)
        tests = d.it.build_tests(aligned_manifest, modes, aligned_dialect, select=select,
                                 include_native=args.all, repo_root=d.repo_root)
        run = d.it.run_tests(tests, conn, aligned_dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    for result in _g(run, "results"):
        status = _g(result, "status")
        name = _g(result, "name")
        if status == "pass":
            print(f"PASS {name}")
        elif status == "fail":
            print(f"FAIL {name} ({_g(result, 'failures')} violating rows)")
        else:
            print(f"ERROR {name}: {_g(result, 'message')}")
    summary = _g(run, "summary")
    print(f"Tests: {_g(summary, 'pass')} passed, {_g(summary, 'fail')} failed, {_g(summary, 'error')} errored")
    run_status = _g(run, "status")
    _write_run_results(d, _g(ctx, "target_dir"), "test", run_status,
                       [_as_dict(r) for r in _g(run, "results")], start)
    return 1 if run_status == "fail" else 0


def _fixtures(d, ctx, manifest, select, start):
    dialect = _g(ctx, "dialect")
    modes = _modes(d, manifest, select, dialect)
    try:
        fixtures = d.cf.load_fixtures(_g(ctx, "project_dir"), _g(_g(ctx, "project"), "fixture_paths"), manifest)
    except d.cf.FixtureError as exc:
        for message in _g(exc, "messages"):
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = _connect(d, ctx)
    try:
        run = d.cf.run_fixtures(fixtures, manifest, modes, conn, dialect, select=select, repo_root=d.repo_root)
    finally:
        conn.close()
    for result in _g(run, "results"):
        status = _g(result, "status")
        name = _g(result, "name")
        message = _g(result, "message")
        if status == "pass":
            print(f"PASS {name} ({message})")
        elif status == "fail":
            print(f"FAIL {name}: {message}")
        else:
            print(f"ERROR {name}: {message}")
    summary = _g(run, "summary")
    print(f"Fixtures: {_g(summary, 'pass')} passed, {_g(summary, 'fail')} failed, {_g(summary, 'error')} errored")
    run_status = _g(run, "status")
    _write_run_results(d, _g(ctx, "target_dir"), "test", run_status,
                       [_as_dict(r) for r in _g(run, "results")], start)
    return 1 if run_status == "fail" else 0


def _unlock(args, d):
    ctx = d.ct.build_context(args, repo_root=d.repo_root)
    conn = _connect(d, ctx)
    try:
        released = d.de.release_lock(conn, _g(ctx, "dialect"), _audit_schema(ctx),
                                     _g(_g(ctx, "project"), "name"),
                                     _g(_g(ctx, "target"), "target_name"),
                                     repo_root=d.repo_root)
    finally:
        conn.close()
    print(f"Released {released} lock(s)")
    return 0


_VERBS = {
    "debug": _debug,
    "plan": _plan,
    "apply": _apply,
    "test": _test,
    "unlock": _unlock,
}
