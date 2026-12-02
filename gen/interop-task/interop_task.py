"""Interop task: the dmt import and dbt verbs."""

import argparse
import difflib
import importlib.util
import os
import sys


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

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
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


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
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _Exit(status)


def _build_parser(compile_task):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_subs = imp.add_subparsers(dest="subcommand", required=True)

    wh = imp_subs.add_parser("warehouse", allow_abbrev=False)
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", metavar="S", action="append", required=True,
                    help="Schema to import (repeatable)")
    wh.add_argument("--out", metavar="DIR", required=True,
                    help="Directory for the model files, relative to the project directory")
    wh.add_argument("--overwrite", action="store_true",
                    help="Replace files that already exist")
    wh.add_argument("--fold-case", choices=["lower", "preserve"], default=None,
                    help="Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)")
    wh.add_argument("--no-constraint-names", action="store_true",
                    help="Leave constraint names out of the model files")

    ddl = imp_subs.add_parser("ddl", allow_abbrev=False)
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", metavar="TYPE", required=True,
                     help="SQL dialect of the files, as an adapter type")
    ddl.add_argument("--out", metavar="DIR", required=True,
                     help="Directory for the model files, relative to the project directory")
    ddl.add_argument("--default-schema", metavar="S", default="public",
                     help="Schema for tables that name none (default: public)")
    ddl.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    ddl.add_argument("files", metavar="FILE", nargs="+",
                     help="DDL file to import (one or more)")

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_subs = dbt.add_subparsers(dest="subcommand", required=True)

    exp = dbt_subs.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", metavar="DIR", required=True,
                     help="Directory for the dbt YAML files")
    exp.add_argument("--contracts", action="store_true",
                     help="Also write model contracts with enforced column types and constraints")
    exp.add_argument("--no-dbt-utils", action="store_true",
                     help="Use only dbt's builtin tests, never dbt_utils tests")
    exp.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    exp.add_argument("--check", action="store_true",
                     help="Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write")

    lin = dbt_subs.add_parser("lineage", allow_abbrev=False)
    compile_task.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", metavar="FILE", required=True,
                     help="The dbt manifest.json to read")

    return parser, {"ddl": ddl}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_LOWER_FOLD = ("snowflake", "oracle")


def _relation_key(node):
    database = _get(node, "database")
    schema = _get(node, "schema")
    name = _get(node, "name")
    if database is None:
        key = "%s.%s" % (schema, name)
    else:
        key = "%s.%s.%s" % (database, schema, name)
    return key.lower()


def _with_nodes(catalog, nodes):
    if isinstance(catalog, dict):
        merged = dict(catalog)
        merged["nodes"] = nodes
        return merged
    import copy
    merged = copy.copy(catalog)
    setattr(merged, "nodes", nodes)
    return merged


def _write_models(files, out_dir, overwrite, repo_root):
    reverse_engineer = _load("reverse-engineer", "reverse_engineer", repo_root)
    paths = reverse_engineer.write_model_files(files, out_dir, overwrite=overwrite)
    for path in paths:
        print(path)
    print("Imported %d table(s)" % len(files))
    return 0


def _compile(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    if not _get(outcome, "ok"):
        return ctx, None
    return ctx, _get(outcome, "manifest")


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _import_warehouse(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    connectors = _load("connectors", "connectors", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    reverse_engineer = _load("reverse-engineer", "reverse_engineer", repo_root)

    ctx = compile_task.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    try:
        connection = connectors.connect(target, repo_root=repo_root)
    except connectors.ConnectionFailed as exc:
        sys.stderr.write("error: %s\n" % exc)
        return 4
    with connection:
        catalog = introspector.introspect(
            connection, dialect, list(args.schema),
            database=_get(target, "database"), repo_root=repo_root)

    fold_case = args.fold_case
    if fold_case is None:
        fold_case = "lower" if _get(target, "type") in _LOWER_FOLD else "preserve"
    if args.no_constraint_names:
        keep = False
    else:
        keep = bool(_get(_get(dialect, "capabilities"), "constraint_names"))
    files = reverse_engineer.to_model_files(
        catalog, fold_case=fold_case, keep_constraint_names=keep)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _write_models(files, out_dir, args.overwrite, repo_root)


def _import_ddl(args, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    ddl_importer = _load("ddl-importer", "ddl_importer", repo_root)
    registry = _load("dialect-registry", "dialect_registry", repo_root)
    reverse_engineer = _load("reverse-engineer", "reverse_engineer", repo_root)

    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)

    merged = {}
    first_catalog = None
    for file_path in args.files:
        with open(file_path, encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(
            text, args.dialect, default_schema=args.default_schema, repo_root=repo_root)
        catalog = _get(result, "catalog")
        if first_catalog is None:
            first_catalog = catalog
        warnings = list(_get(result, "warnings") or [])
        nodes = _get(catalog, "nodes") or {}
        for uid, node in nodes.items():
            key = _relation_key(node)
            if key in merged:
                warnings.append(
                    "table %s is defined again in %s; the later definition replaces the earlier one"
                    % (key, file_path))
                del merged[key]
            merged[key] = (uid, node)
        for warning in warnings:
            sys.stderr.write("warning: %s\n" % warning)

    catalog = _with_nodes(first_catalog, {uid: node for uid, node in merged.values()})

    dialect = registry.get_dialect(args.dialect, repo_root=repo_root)
    fold_case = "lower" if args.dialect in _LOWER_FOLD else "preserve"
    keep = bool(_get(_get(dialect, "capabilities"), "constraint_names"))
    files = reverse_engineer.to_model_files(
        catalog, fold_case=fold_case, keep_constraint_names=keep)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _write_models(files, out_dir, args.overwrite, repo_root)


def _dbt_export(args, repo_root):
    ctx, manifest = _compile(args, repo_root)
    if manifest is None:
        return 1
    dbt_exporter = _load("dbt-exporter", "dbt_exporter", repo_root)
    files = dbt_exporter.export(
        manifest, _get(ctx, "dialect"), contracts=args.contracts,
        dbt_utils=not args.no_dbt_utils, repo_root=repo_root)

    if args.check:
        out_of_date = False
        for rel, text in files.items():
            path = os.path.join(args.out, rel)
            current = ""
            if os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    current = fh.read()
            if current != text:
                out_of_date = True
                diff = difflib.unified_diff(
                    current.splitlines(keepends=True), text.splitlines(keepends=True),
                    fromfile=path, tofile=path + " (expected)")
                sys.stdout.write("".join(diff))
                sys.stderr.write("%s is out of date\n" % path)
        if not out_of_date:
            print("dbt files are up to date")
            return 0
        sys.stderr.write("run dmt dbt export --overwrite to regenerate\n")
        return 1

    paths = [os.path.join(args.out, rel) for rel in files]
    if not args.overwrite:
        existing = [p for p in paths if os.path.exists(p)]
        if existing:
            for path in existing:
                sys.stderr.write(
                    "error: %s already exists; use --overwrite to replace it\n" % path)
            return 1
    for rel, text in files.items():
        path = os.path.join(args.out, rel)
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(path)
    return 0


def _dbt_lineage(args, repo_root):
    _ctx, manifest = _compile(args, repo_root)
    if manifest is None:
        return 1
    dbt_importer = _load("dbt-importer", "dbt_importer", repo_root)
    lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)

    nodes = _get(manifest, "nodes") or {}
    entities = [(uid, nodes[uid]) for uid in sorted(nodes) if uid.startswith("entity.")]
    keys = [_relation_key(node) for _uid, node in entities]
    links = dbt_importer.link(lineage, keys)

    for uid, node in entities:
        info = links.get(_relation_key(node))
        if info is None:
            continue
        sources = _get(info, "sources") or []
        models = _get(info, "models") or []
        if not sources and not models:
            continue
        print("%s: %d source(s), %d model(s)" % (_get(node, "name"), len(sources), len(models)))
        for model_id in models:
            print("  %s" % model_id)
    return 0


_VERBS = {
    ("import", "warehouse"): _import_warehouse,
    ("import", "ddl"): _import_ddl,
    ("dbt", "export"): _dbt_export,
    ("dbt", "lineage"): _dbt_lineage,
}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv, *, repo_root=None):
    try:
        compile_task = _load("compile-task", "compile_task", repo_root)
        parser, leaves = _build_parser(compile_task)
        try:
            args = parser.parse_args(list(argv))
        except _UsageError:
            return 3
        except _Exit as exc:
            return exc.status

        if (args.verb, args.subcommand) == ("import", "ddl"):
            registry = _load("dialect-registry", "dialect_registry", repo_root)
            if args.dialect not in registry.adapter_types():
                ddl = leaves["ddl"]
                ddl.print_usage(sys.stderr)
                sys.stderr.write("%s: error: unknown adapter type %r\n" % (ddl.prog, args.dialect))
                return 3

        return _VERBS[(args.verb, args.subcommand)](args, repo_root)
    except Exception as exc:  # noqa: BLE001 - no exception escapes main
        sys.stderr.write("error: %s\n" % exc)
        return 1
