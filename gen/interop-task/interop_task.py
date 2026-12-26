"""Interop task: the ``dmt import`` and ``dmt dbt`` verbs."""

import argparse
import dataclasses
import difflib
import importlib.util
import os
import sys


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load(slug, module_name, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_dir = os.path.join(base, module_name)
    pkg_init = os.path.join(pkg_dir, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        locations = [pkg_dir]
    else:
        path = os.path.join(base, module_name + ".py")
        locations = None
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# --------------------------------------------------------------------------
# Argument parsing
# --------------------------------------------------------------------------

def _build_parser(compile_task):
    top = argparse.ArgumentParser(prog="dmt", allow_abbrev=False)
    verbs = top.add_subparsers(dest="verb", required=True)

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="subcommand", required=True)

    wh = imp_sub.add_parser("warehouse", allow_abbrev=False)
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", action="append", required=True, metavar="S",
                    help="Schema to import (repeatable)")
    wh.add_argument("--out", required=True, metavar="DIR",
                    help="Directory for the model files, relative to the project directory")
    wh.add_argument("--overwrite", action="store_true",
                    help="Replace files that already exist")
    wh.add_argument("--fold-case", choices=["lower", "preserve"], default=None,
                    help="Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)")
    wh.add_argument("--no-constraint-names", action="store_true",
                    help="Leave constraint and index names out of the model files")

    ddl = imp_sub.add_parser("ddl", allow_abbrev=False)
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", required=True, metavar="TYPE",
                     help="SQL dialect of the files, as an adapter type")
    ddl.add_argument("--out", required=True, metavar="DIR",
                     help="Directory for the model files, relative to the project directory")
    ddl.add_argument("--default-schema", default="public", metavar="S",
                     help="Schema for tables that name none (default: public)")
    ddl.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    ddl.add_argument("files", nargs="+", metavar="FILE",
                     help="DDL file to import (one or more)")

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="subcommand", required=True)

    exp = dbt_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", required=True, metavar="DIR",
                     help="Directory for the dbt YAML files")
    exp.add_argument("--contracts", action="store_true",
                     help="Also write model contracts with enforced column types and constraints")
    exp.add_argument("--no-dbt-utils", action="store_true",
                     help="Use only dbt's builtin tests, never dbt_utils tests")
    exp.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    exp.add_argument("--check", action="store_true",
                     help="Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write")

    lin = dbt_sub.add_parser("lineage", allow_abbrev=False)
    compile_task.add_common_arguments(lin)
    lin.add_argument("--dbt-manifest", required=True, metavar="FILE",
                     help="The dbt manifest.json to read")

    return top, ddl


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _relation_key(node):
    parts = []
    database = _get(node, "database")
    if database:
        parts.append(database)
    parts.append(_get(node, "schema"))
    parts.append(_get(node, "name"))
    return ".".join(parts).lower()


def _conversion_options(dialect, adapter_type, fold_case, no_names):
    caps = _get(dialect, "capabilities")
    if fold_case is None:
        fold_case = "lower" if adapter_type in ("snowflake", "oracle") else "preserve"
    keep_constraint_names = False if no_names else _get(caps, "constraint_names")
    keep_index_names = not no_names
    defaults = _get(caps, "defaults")
    modes = _get(caps, "modes")
    fk_modes = _get(modes, "foreign_key") or ()
    if _get(defaults, "foreign_key") != "native" and "native" in fk_modes:
        fk_enforcement = "native"
    else:
        fk_enforcement = None
    return {
        "fold_case": fold_case,
        "keep_constraint_names": keep_constraint_names,
        "keep_index_names": keep_index_names,
        "foreign_key_enforcement": fk_enforcement,
    }


def _with_nodes(catalog, nodes):
    if isinstance(catalog, dict):
        return {**catalog, "nodes": nodes}
    return dataclasses.replace(catalog, nodes=nodes)


def _compile(compile_task, args, repo_root):
    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    if not _get(outcome, "ok"):
        return ctx, None
    return ctx, _get(outcome, "manifest")


# --------------------------------------------------------------------------
# Verbs
# --------------------------------------------------------------------------

def _import_warehouse(compile_task, args, repo_root):
    connectors = _load("connectors", "connectors", repo_root)
    introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
    reverse = _load("reverse-engineer", "reverse_engineer", repo_root)

    ctx = compile_task.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    connection = connectors.connect(target, repo_root=repo_root)
    with connection:
        catalog = introspector.introspect(
            connection, dialect, args.schema,
            database=_get(target, "database"), repo_root=repo_root,
        )
    options = _conversion_options(dialect, _get(target, "type"),
                                  args.fold_case, args.no_constraint_names)
    files = reverse.to_model_files(catalog, **options)
    for line in reverse.skipped_tables(catalog):
        print(f"warning: {line}", file=sys.stderr)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    paths = reverse.write_model_files(files, out_dir, overwrite=args.overwrite)
    for path in paths:
        print(path)
    print(f"Imported {len(paths)} table(s)")
    for line in reverse.installed_extensions(catalog):
        print(f"note: {line}", file=sys.stderr)
    return 0


def _import_ddl(compile_task, args, repo_root):
    ddl_importer = _load("ddl-importer", "ddl_importer", repo_root)
    registry = _load("dialect-registry", "dialect_registry", repo_root)
    reverse = _load("reverse-engineer", "reverse_engineer", repo_root)

    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)
    base = None
    merged = {}
    for file in args.files:
        with open(file, encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(
            text, args.dialect, default_schema=args.default_schema, repo_root=repo_root
        )
        for warning in _get(result, "warnings") or []:
            print(f"warning: {warning}", file=sys.stderr)
        catalog = _get(result, "catalog")
        if base is None:
            base = catalog
        for uid, node in (_get(catalog, "nodes") or {}).items():
            key = _relation_key(node)
            if key in merged:
                print(
                    f"warning: table {key} is defined again in {file}; "
                    "the later definition replaces the earlier one",
                    file=sys.stderr,
                )
            merged[key] = (uid, node)
    catalog = _with_nodes(base, {uid: node for uid, node in merged.values()})

    dialect = registry.get_dialect(args.dialect, repo_root=repo_root)
    options = _conversion_options(dialect, args.dialect, None, False)
    files = reverse.to_model_files(catalog, **options)
    out_dir = os.path.join(_get(ctx, "project_dir"), args.out)
    paths = reverse.write_model_files(files, out_dir, overwrite=args.overwrite)
    for path in paths:
        print(path)
    print(f"Imported {len(paths)} table(s)")
    return 0


def _dbt_export(compile_task, args, repo_root):
    exporter = _load("dbt-exporter", "dbt_exporter", repo_root)
    ctx, manifest = _compile(compile_task, args, repo_root)
    if manifest is None:
        return 1
    files = exporter.export(
        manifest, _get(ctx, "dialect"),
        contracts=args.contracts, dbt_utils=not args.no_dbt_utils,
        repo_root=repo_root,
    )
    entries = [(os.path.join(args.out, rel), text) for rel, text in files.items()]

    if args.check:
        stale = False
        for path, expected in entries:
            if os.path.exists(path):
                with open(path, encoding="utf-8", newline="") as fh:
                    current = fh.read()
            else:
                current = ""
            if current != expected:
                stale = True
                diff = difflib.unified_diff(
                    current.splitlines(keepends=True),
                    expected.splitlines(keepends=True),
                    fromfile=path,
                    tofile=path + " (expected)",
                )
                sys.stdout.write("".join(diff))
                print(f"{path} is out of date", file=sys.stderr)
        if not stale:
            print("dbt files are up to date")
            return 0
        print("run dmt dbt export --overwrite to regenerate", file=sys.stderr)
        return 1

    if not args.overwrite:
        for path, _ in entries:
            if os.path.exists(path):
                print(f"error: {path} already exists (use --overwrite to replace it)",
                      file=sys.stderr)
                return 1
    for path, text in entries:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        print(path)
    return 0


def _dbt_lineage(compile_task, args, repo_root):
    importer = _load("dbt-importer", "dbt_importer", repo_root)
    _, manifest = _compile(compile_task, args, repo_root)
    if manifest is None:
        return 1
    lineage = importer.read_dbt_manifest(args.dbt_manifest)
    nodes = _get(manifest, "nodes") or {}
    entities = [(uid, nodes[uid]) for uid in sorted(nodes) if uid.startswith("entity.")]
    keys = [_relation_key(node) for _, node in entities]
    links = importer.link(lineage, keys)
    for (uid, node), key in zip(entities, keys):
        entry = _get(links, key)
        sources = list(_get(entry, "sources") or []) if entry is not None else []
        models = list(_get(entry, "models") or []) if entry is not None else []
        if not sources and not models:
            continue
        print(f"{_get(node, 'name')}: {len(sources)} source(s), {len(models)} model(s)")
        for model in models:
            print(f"  {model}")
    return 0


_VERBS = {
    ("import", "warehouse"): _import_warehouse,
    ("import", "ddl"): _import_ddl,
    ("dbt", "export"): _dbt_export,
    ("dbt", "lineage"): _dbt_lineage,
}


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------

def _is_connection_failed(exc):
    return any(cls.__name__ == "ConnectionFailed" for cls in type(exc).__mro__)


def _main(argv, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    parser, ddl_parser = _build_parser(compile_task)
    try:
        args = parser.parse_args(argv)
        if args.verb == "import" and args.subcommand == "ddl":
            registry = _load("dialect-registry", "dialect_registry", repo_root)
            if args.dialect not in registry.adapter_types():
                ddl_parser.error(f"argument --dialect: invalid adapter type: {args.dialect}")
    except SystemExit as exit_:
        return 0 if exit_.code in (0, None) else 3
    return _VERBS[(args.verb, args.subcommand)](compile_task, args, repo_root)


def main(argv, *, repo_root=None):
    try:
        return _main(list(argv), repo_root)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4 if _is_connection_failed(exc) else 1
