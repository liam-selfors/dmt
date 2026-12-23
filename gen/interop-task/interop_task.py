"""dmt import and dbt verbs: move models in and out of dmt."""

import argparse
import dataclasses
import difflib
import importlib.util
import os
import sys


_HELP = {
    "schema": "Schema to import (repeatable)",
    "import_out": "Directory for the model files, relative to the project directory",
    "overwrite": "Replace files that already exist",
    "fold_case": "Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)",
    "no_constraint_names": "Leave constraint and index names out of the model files",
    "dialect": "SQL dialect of the files, as an adapter type",
    "default_schema": "Schema for tables that name none (default: public)",
    "FILE": "DDL file to import (one or more)",
    "dbt_out": "Directory for the dbt YAML files",
    "contracts": "Also write model contracts with enforced column types and constraints",
    "no_dbt_utils": "Use only dbt's builtin tests, never dbt_utils tests",
    "check": "Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write",
    "dbt_manifest": "The dbt manifest.json to read",
}

_LOWER_CASE_ADAPTERS = ("snowflake", "oracle")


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
            return d
        d = parent


def _load(slug, name, repo_root):
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, name + ".py")
    package_init = os.path.join(base, name, "__init__.py")
    is_package = not os.path.isfile(flat)
    path = package_init if is_package else flat
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    if is_package:
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(name, path)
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

class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _ConfigError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _ParserExit(3)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)


def _build_parser(compile_task):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", parser_class=_Parser)
    verbs.required = True

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="subcommand", parser_class=_Parser)
    imp_sub.required = True

    wh = imp_sub.add_parser("warehouse", allow_abbrev=False)
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", metavar="S", action="append", required=True,
                    help=_HELP["schema"])
    wh.add_argument("--out", metavar="DIR", required=True, help=_HELP["import_out"])
    wh.add_argument("--overwrite", action="store_true", help=_HELP["overwrite"])
    wh.add_argument("--fold-case", choices=["lower", "preserve"], default=None,
                    help=_HELP["fold_case"])
    wh.add_argument("--no-constraint-names", action="store_true",
                    help=_HELP["no_constraint_names"])

    ddl = imp_sub.add_parser("ddl", allow_abbrev=False)
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", metavar="TYPE", required=True, help=_HELP["dialect"])
    ddl.add_argument("--out", metavar="DIR", required=True, help=_HELP["import_out"])
    ddl.add_argument("--default-schema", metavar="S", default="public",
                     help=_HELP["default_schema"])
    ddl.add_argument("--overwrite", action="store_true", help=_HELP["overwrite"])
    ddl.add_argument("FILE", nargs="+", help=_HELP["FILE"])

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="subcommand", parser_class=_Parser)
    dbt_sub.required = True

    exp = dbt_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", metavar="DIR", required=True, help=_HELP["dbt_out"])
    exp.add_argument("--contracts", action="store_true", help=_HELP["contracts"])
    exp.add_argument("--no-dbt-utils", action="store_true", help=_HELP["no_dbt_utils"])
    exp.add_argument("--overwrite", action="store_true", help=_HELP["overwrite"])
    exp.add_argument("--check", action="store_true", help=_HELP["check"])

    lin = dbt_sub.add_parser("lineage", allow_abbrev=False)
    compile_task.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", metavar="FILE", required=True,
                     help=_HELP["dbt_manifest"])

    return parser, ddl


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _context(compile_task, args, needs_target, repo_root):
    try:
        return compile_task.build_context(args, needs_target=needs_target, repo_root=repo_root)
    except Exception as exc:
        raise _ConfigError(str(exc))


def _relation_key(node):
    parts = [_get(node, "database"), _get(node, "schema"), _get(node, "name")]
    return ".".join(str(p) for p in parts if p is not None).lower()


def _conversion_options(dialect, no_constraint_names):
    caps = _get(dialect, "capabilities")
    if no_constraint_names:
        keep_constraint_names = False
        keep_index_names = False
    else:
        keep_constraint_names = _get(caps, "constraint_names")
        keep_index_names = True
    fk_default = _get(_get(caps, "defaults"), "foreign_key")
    fk_modes = _get(_get(caps, "modes"), "foreign_key")
    if fk_default != "native" and "native" in fk_modes:
        fk_enforcement = "native"
    else:
        fk_enforcement = None
    return keep_constraint_names, keep_index_names, fk_enforcement


def _convert_and_write(reverse_engineer, catalog, dialect, fold_case,
                       no_constraint_names, out_dir, overwrite):
    keep_names, keep_index, fk_enforcement = _conversion_options(dialect, no_constraint_names)
    files = reverse_engineer.to_model_files(
        catalog,
        fold_case=fold_case,
        keep_constraint_names=keep_names,
        keep_index_names=keep_index,
        foreign_key_enforcement=fk_enforcement,
    )
    written = reverse_engineer.write_model_files(files, out_dir, overwrite=overwrite)
    for path in written:
        print(path)
    print("Imported %d table(s)" % len(written))
    return 0


def _compile(compile_task, args, repo_root):
    ctx = _context(compile_task, args, True, repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    if not _get(outcome, "ok"):
        return ctx, None
    return ctx, _get(outcome, "manifest")


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _import_warehouse(args, compile_task, repo_root):
    ctx = _context(compile_task, args, True, repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    connectors = _load("connectors", "connectors", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    reverse_engineer = _load("reverse-engineer", "reverse_engineer", repo_root)
    conn = connectors.connect(target, repo_root=repo_root)
    with conn:
        catalog = introspector.introspect(conn, dialect, list(args.schema), repo_root=repo_root)
    fold_case = args.fold_case
    if fold_case is None:
        fold_case = "lower" if _get(target, "type") in _LOWER_CASE_ADAPTERS else "preserve"
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _convert_and_write(reverse_engineer, catalog, dialect, fold_case,
                              args.no_constraint_names, out_dir, args.overwrite)


def _import_ddl(args, compile_task, repo_root):
    ctx = _context(compile_task, args, False, repo_root)
    ddl_importer = _load("ddl-importer", "ddl_importer", repo_root)
    reverse_engineer = _load("reverse-engineer", "reverse_engineer", repo_root)
    dialect_registry = _load("dialect-registry", "dialect_registry", repo_root)

    base_catalog = None
    nodes = {}
    uid_by_key = {}
    for path in args.FILE:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        result = ddl_importer.import_ddl(text, args.dialect,
                                         default_schema=args.default_schema,
                                         repo_root=repo_root)
        catalog = _get(result, "catalog")
        if base_catalog is None:
            base_catalog = catalog
        for warning in _get(result, "warnings") or []:
            print("warning: %s" % warning, file=sys.stderr)
        for uid, node in (_get(catalog, "nodes") or {}).items():
            key = _relation_key(node)
            if key in uid_by_key:
                print("warning: table %s is defined again in %s; "
                      "the later definition replaces the earlier one" % (key, path),
                      file=sys.stderr)
                del nodes[uid_by_key[key]]
            nodes[uid] = node
            uid_by_key[key] = uid

    if isinstance(base_catalog, dict):
        merged = dict(base_catalog)
        merged["nodes"] = nodes
    else:
        merged = dataclasses.replace(base_catalog, nodes=nodes)

    dialect = dialect_registry.get_dialect(args.dialect, repo_root=repo_root)
    fold_case = "lower" if args.dialect in _LOWER_CASE_ADAPTERS else "preserve"
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    return _convert_and_write(reverse_engineer, merged, dialect, fold_case,
                              False, out_dir, args.overwrite)


def _read_current(path):
    if not os.path.exists(path):
        return ""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _dbt_export(args, compile_task, repo_root):
    ctx, manifest = _compile(compile_task, args, repo_root)
    if manifest is None:
        return 1
    exporter = _load("dbt-exporter", "dbt_exporter", repo_root)
    files = exporter.export(manifest, _get(ctx, "dialect"),
                            contracts=args.contracts,
                            dbt_utils=not args.no_dbt_utils,
                            repo_root=repo_root)
    entries = [(os.path.join(args.out, rel), text) for rel, text in files.items()]

    if args.check:
        differs = False
        for path, text in entries:
            current = _read_current(path)
            if current != text:
                differs = True
                diff = difflib.unified_diff(
                    current.splitlines(keepends=True),
                    text.splitlines(keepends=True),
                    fromfile=path,
                    tofile=path + " (expected)",
                )
                print("".join(diff), end="")
                print("%s is out of date" % path, file=sys.stderr)
        if not differs:
            print("dbt files are up to date")
            return 0
        print("run dmt dbt export --overwrite to regenerate", file=sys.stderr)
        return 1

    if not args.overwrite:
        existing = [path for path, _ in entries if os.path.exists(path)]
        if existing:
            for path in existing:
                print("error: %s already exists; use --overwrite to replace it" % path,
                      file=sys.stderr)
            return 1
    for path, text in entries:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        print(path)
    return 0


def _dbt_lineage(args, compile_task, repo_root):
    ctx, manifest = _compile(compile_task, args, repo_root)
    if manifest is None:
        return 1
    dbt_importer = _load("dbt-importer", "dbt_importer", repo_root)
    lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
    nodes = _get(manifest, "nodes") or {}
    entities = [(uid, nodes[uid]) for uid in sorted(nodes) if uid.startswith("entity.")]
    keys = sorted({_relation_key(node) for _, node in entities})
    links = dbt_importer.link(lineage, keys)
    for uid, node in entities:
        found = links.get(_relation_key(node))
        if found is None:
            continue
        sources = list(_get(found, "sources") or [])
        models = list(_get(found, "models") or [])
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
        parser, ddl_parser = _build_parser(compile_task)
        try:
            args = parser.parse_args(list(argv))
            if args.verb == "import" and args.subcommand == "ddl":
                dialect_registry = _load("dialect-registry", "dialect_registry", repo_root)
                if args.dialect not in dialect_registry.adapter_types():
                    ddl_parser.error("argument --dialect: unknown adapter type %r" % args.dialect)
        except _ParserExit as exc:
            return exc.status
        return _VERBS[(args.verb, args.subcommand)](args, compile_task, repo_root)
    except _ConfigError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 3
    except _ParserExit as exc:
        return exc.status
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        names = {cls.__name__ for cls in type(exc).__mro__}
        if "ConnectionFailed" in names:
            return 4
        return 1
