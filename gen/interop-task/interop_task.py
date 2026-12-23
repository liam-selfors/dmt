"""dmt import / dbt verbs: move models in and out of dmt."""

import argparse
import dataclasses
import difflib
import importlib.util
import os
import sys

_DEPS = {
    "compile_task": "compile-task",
    "catalog_introspector": "catalog-introspector",
    "connectors": "connectors",
    "dbt_exporter": "dbt-exporter",
    "dbt_importer": "dbt-importer",
    "ddl_importer": "ddl-importer",
    "dialect_registry": "dialect-registry",
    "reverse_engineer": "reverse-engineer",
}


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(module_name, repo_root, cache):
    if module_name in cache:
        return cache[module_name]
    slug = _DEPS[module_name]
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, module_name, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = pkg_init if is_pkg else os.path.join(base, module_name + ".py")
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        cache[module_name] = existing
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name,
        path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    cache[module_name] = module
    return module


def _build_parser(compile_task):
    parser = argparse.ArgumentParser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb")
    verbs.required = True

    imp = verbs.add_parser("import", allow_abbrev=False)
    imp_sub = imp.add_subparsers(dest="subcommand")
    imp_sub.required = True

    wh = imp_sub.add_parser("warehouse", allow_abbrev=False)
    compile_task.add_common_arguments(wh)
    wh.add_argument("--schema", action="append", required=True,
                    help="Schema to import (repeatable)")
    wh.add_argument("--out", required=True,
                    help="Directory for the model files, relative to the project directory")
    wh.add_argument("--overwrite", action="store_true",
                    help="Replace files that already exist")
    wh.add_argument("--fold-case", choices=["lower", "preserve"], default=None,
                    help="Name case: lower or preserve (default: lower on Snowflake and Oracle, else preserve)")
    wh.add_argument("--no-constraint-names", action="store_true",
                    help="Leave constraint names out of the model files")

    ddl = imp_sub.add_parser("ddl", allow_abbrev=False)
    compile_task.add_common_arguments(ddl)
    ddl.add_argument("--dialect", required=True,
                     help="SQL dialect of the files, as an adapter type")
    ddl.add_argument("--out", required=True,
                     help="Directory for the model files, relative to the project directory")
    ddl.add_argument("--default-schema", default="public",
                     help="Schema for tables that name none (default: public)")
    ddl.add_argument("--overwrite", action="store_true",
                     help="Replace files that already exist")
    ddl.add_argument("files", nargs="+", metavar="FILE",
                     help="DDL file to import (one or more)")

    dbt = verbs.add_parser("dbt", allow_abbrev=False)
    dbt_sub = dbt.add_subparsers(dest="subcommand")
    dbt_sub.required = True

    exp = dbt_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--out", required=True,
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
    lin.add_argument("--dbt-manifest", required=True,
                     help="The dbt manifest.json to read")

    return parser, ddl


def main(argv, *, repo_root=None):
    cache = {}
    try:
        compile_task = _load("compile_task", repo_root, cache)
        parser, ddl_parser = _build_parser(compile_task)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    try:
        args = parser.parse_args(list(argv))
        if args.verb == "import" and args.subcommand == "ddl":
            registry = _load("dialect_registry", repo_root, cache)
            if args.dialect not in registry.adapter_types():
                ddl_parser.error(f"--dialect must be an adapter type, not {args.dialect!r}")
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 3
    try:
        if args.verb == "import" and args.subcommand == "warehouse":
            return _import_warehouse(args, repo_root, cache)
        if args.verb == "import":
            return _import_ddl(args, repo_root, cache)
        if args.subcommand == "export":
            return _dbt_export(args, repo_root, cache)
        return _dbt_lineage(args, repo_root, cache)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        connection_failed = getattr(cache.get("connectors"), "ConnectionFailed", None)
        if isinstance(connection_failed, type) and isinstance(exc, connection_failed):
            return 4
        return 1


def _conversion_options(dialect):
    caps = _get(dialect, "capabilities")
    defaults = _get(caps, "defaults") or {}
    modes = _get(caps, "modes") or {}
    fk_modes = _get(modes, "foreign_key") or ()
    if _get(defaults, "foreign_key") != "native" and "native" in fk_modes:
        fk_enforcement = "native"
    else:
        fk_enforcement = None
    return bool(_get(caps, "constraint_names")), fk_enforcement


def _convert_and_write(catalog, adapter_type, fold_case, keep_names, dialect,
                       project_dir, args, repo_root, cache):
    reverse_engineer = _load("reverse_engineer", repo_root, cache)
    caps_names, fk_enforcement = _conversion_options(dialect)
    if fold_case is None:
        fold_case = "lower" if adapter_type in ("snowflake", "oracle") else "preserve"
    if keep_names is None:
        keep_names = caps_names
    files = reverse_engineer.to_model_files(
        catalog,
        fold_case=fold_case,
        keep_constraint_names=keep_names,
        foreign_key_enforcement=fk_enforcement,
    )
    out_dir = os.path.join(project_dir, args.out)
    paths = reverse_engineer.write_model_files(files, out_dir, overwrite=args.overwrite)
    for path in paths:
        print(path)
    print(f"Imported {len(paths)} table(s)")
    return 0


def _import_warehouse(args, repo_root, cache):
    compile_task = _load("compile_task", repo_root, cache)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    connectors = _load("connectors", repo_root, cache)
    introspector = _load("catalog_introspector", repo_root, cache)
    with connectors.connect(target, repo_root=repo_root) as conn:
        catalog = introspector.introspect(conn, dialect, list(args.schema), repo_root=repo_root)
    keep_names = False if args.no_constraint_names else None
    return _convert_and_write(catalog, _get(target, "type"), args.fold_case, keep_names,
                              dialect, _get(ctx, "project_dir"), args, repo_root, cache)


def _relation_key(node):
    database = _get(node, "database")
    key = f"{_get(node, 'schema')}.{_get(node, 'name')}"
    if database is not None:
        key = f"{database}.{key}"
    return key.lower()


def _import_ddl(args, repo_root, cache):
    compile_task = _load("compile_task", repo_root, cache)
    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)
    ddl_importer = _load("ddl_importer", repo_root, cache)
    registry = _load("dialect_registry", repo_root, cache)
    dialect = registry.get_dialect(args.dialect, repo_root=repo_root)

    base = None
    merged = {}
    warnings = []
    for file_path in args.files:
        with open(file_path, encoding="utf-8") as fh:
            text = fh.read()
        result = ddl_importer.import_ddl(text, args.dialect,
                                         default_schema=args.default_schema,
                                         repo_root=repo_root)
        catalog = _get(result, "catalog")
        if base is None:
            base = catalog
        warnings.extend(_get(result, "warnings") or [])
        for unique_id, node in (_get(catalog, "nodes") or {}).items():
            key = _relation_key(node)
            if key in merged:
                warnings.append(
                    f"table {key} is defined again in {file_path}; "
                    "the later definition replaces the earlier one"
                )
            merged[key] = (unique_id, node)

    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)

    nodes = {unique_id: node for unique_id, node in merged.values()}
    if isinstance(base, dict):
        catalog = dict(base)
        catalog["nodes"] = nodes
    else:
        catalog = dataclasses.replace(base, nodes=nodes)

    return _convert_and_write(catalog, args.dialect, None, None, dialect,
                              _get(ctx, "project_dir"), args, repo_root, cache)


def _compile(args, repo_root, cache):
    compile_task = _load("compile_task", repo_root, cache)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    return ctx, outcome


def _dbt_export(args, repo_root, cache):
    ctx, outcome = _compile(args, repo_root, cache)
    if not _get(outcome, "ok"):
        return 1
    dbt_exporter = _load("dbt_exporter", repo_root, cache)
    files = dbt_exporter.export(
        _get(outcome, "manifest"),
        _get(ctx, "dialect"),
        contracts=args.contracts,
        dbt_utils=not args.no_dbt_utils,
        repo_root=repo_root,
    )
    targets = [(os.path.join(args.out, rel), text) for rel, text in files.items()]

    if args.check:
        differs = False
        for path, text in targets:
            current = ""
            if os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    current = fh.read()
            if current != text:
                differs = True
                diff = difflib.unified_diff(
                    current.splitlines(keepends=True),
                    text.splitlines(keepends=True),
                    fromfile=path,
                    tofile=path + " (expected)",
                )
                sys.stdout.write("".join(diff))
                print(f"{path} is out of date", file=sys.stderr)
        if not differs:
            print("dbt files are up to date")
            return 0
        print("run dmt dbt export --overwrite to regenerate", file=sys.stderr)
        return 1

    if not args.overwrite:
        existing = [path for path, _ in targets if os.path.exists(path)]
        if existing:
            for path in existing:
                print(f"error: {path} already exists; use --overwrite to replace it",
                      file=sys.stderr)
            return 1
    for path, text in targets:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(path)
    return 0


def _dbt_lineage(args, repo_root, cache):
    _ctx, outcome = _compile(args, repo_root, cache)
    if not _get(outcome, "ok"):
        return 1
    dbt_importer = _load("dbt_importer", repo_root, cache)
    lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
    manifest = _get(outcome, "manifest")
    entities = [
        (unique_id, node)
        for unique_id, node in sorted((_get(manifest, "nodes") or {}).items())
        if unique_id.startswith("entity.")
    ]
    keys = [_relation_key(node) for _, node in entities]
    links = dbt_importer.link(lineage, keys) or {}
    for (_unique_id, node), key in zip(entities, keys):
        entry = _get(links, key)
        sources = list(_get(entry, "sources") or [])
        models = list(_get(entry, "models") or [])
        if not sources and not models:
            continue
        print(f"{_get(node, 'name')}: {len(sources)} source(s), {len(models)} model(s)")
        for model_id in models:
            print(f"  {model_id}")
    return 0
