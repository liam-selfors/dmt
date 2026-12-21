"""Compile Task: the dmt verbs that work on the model alone, plus the shared
setup (common flags, context building, compile for a target) every other task
reuses."""

import argparse
import dataclasses
import importlib.util
import json
import os
import shutil
import sys

import yaml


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
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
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
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class Context:
    project: object = None
    target: object = None
    dialect: object = None
    project_dir: str = None
    target_dir: str = None


@dataclasses.dataclass
class CompileOutcome:
    manifest: object = None
    diagnostics: list = dataclasses.field(default_factory=list)
    ok: bool = False


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(3, "%s: error: %s\n" % (self.prog, message))


def _parse_vars(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise argparse.ArgumentTypeError("--vars is not valid YAML: %s" % exc)
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("--vars must be a YAML mapping")
    return value


def add_common_arguments(parser):
    parser.add_argument(
        "--project-dir", default=".", metavar="DIR",
        help="Directory holding dmt_project.yml (default: the current directory)")
    parser.add_argument(
        "--profiles-dir", default=None, metavar="DIR",
        help="Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project directory, ~/.dmt, then ~/.dbt)")
    parser.add_argument(
        "--target", default=None, metavar="NAME",
        help="Target of the profile to use (default: DMT_TARGET, then the profile's target)")
    parser.add_argument(
        "--vars", default=None, type=_parse_vars, metavar="YAML",
        help="Project variables as a YAML mapping, e.g. '{region: eu}'")
    parser.add_argument(
        "--log-format", default=None, choices=["text", "json"],
        help="Log output format: text or json")
    parser.add_argument(
        "--log-level", default="info", choices=["debug", "info", "warn", "error"],
        metavar="LEVEL",
        help="Lowest log level shown: debug, info, warn or error (default: info)")


def _add_selection(parser):
    parser.add_argument(
        "-s", "--select", nargs="+", action="append", default=None, metavar="S",
        help="Include the nodes these selectors match (repeatable)")
    parser.add_argument(
        "--exclude", nargs="+", action="append", default=None, metavar="S",
        help="Leave out the nodes these selectors match (repeatable)")


def _add_state(parser):
    parser.add_argument(
        "--state", default=None, metavar="DIR",
        help="Directory holding a previous manifest.json, compared by state: selectors")


def _build_parser():
    parser = _Parser(prog="dmt", allow_abbrev=False)
    subs = parser.add_subparsers(dest="verb", metavar="VERB")
    subs.required = True

    p = subs.add_parser("parse", allow_abbrev=False)
    add_common_arguments(p)

    p = subs.add_parser("compile", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)
    _add_state(p)

    p = subs.add_parser("ls", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)
    _add_state(p)
    p.add_argument(
        "--output", default="name", choices=["name", "id", "path", "json"],
        help="Output format: name (default), id, path or json")

    p = subs.add_parser("lint", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)

    p = subs.add_parser("deps", allow_abbrev=False)
    add_common_arguments(p)
    p.add_argument(
        "--upgrade", action="store_true",
        help="Ignore package-lock.yml and resolve every package again")

    p = subs.add_parser("clean", allow_abbrev=False)
    add_common_arguments(p)

    subs.add_parser("schema", allow_abbrev=False)
    return parser


def _flatten(groups):
    if groups is None:
        return None
    return [value for group in groups for value in group]


# ---------------------------------------------------------------------------
# Context and compile
# ---------------------------------------------------------------------------

def build_context(args, *, needs_target=True, repo_root=None):
    project_config = _load("project-config", "project_config", repo_root)
    dmt_logging = _load("dmt-logging", "dmt_logging", repo_root)

    project_dir = os.path.abspath(args.project_dir)
    project = project_config.load_project(project_dir, cli_vars=args.vars)
    target_dir = os.path.join(project_dir, _get(project, "target_path"))

    fmt = args.log_format or os.environ.get("DMT_LOG_FORMAT")
    dmt_logging.configure(fmt=fmt, level=args.log_level, stream=sys.stderr,
                          log_path=os.path.join(target_dir, "dmt.log"))

    target = None
    dialect = None
    if needs_target:
        dialect_registry = _load("dialect-registry", "dialect_registry", repo_root)
        target = project_config.load_target(
            project, profiles_dir=args.profiles_dir, target=args.target,
            repo_root=repo_root)
        dialect = dialect_registry.get_dialect(
            _get(target, "type"),
            quoting=_get(project, "quoting")["identifier"],
            repo_root=repo_root)
        defaults = _get(project, "defaults")
        for key in ("schema", "audit_schema"):
            if defaults[key] is None:
                defaults[key] = _get(target, "schema")

    return Context(project=project, target=target, dialect=dialect,
                   project_dir=project_dir, target_dir=target_dir)


def _entity_names(node, dialect):
    names = []
    pk = _get(node, "primary_key")
    if pk is not None:
        names.append(_get(pk, "name"))
    names.extend(_get(k, "name") for k in _get(node, "unique_keys"))
    names.extend(_get(k, "name") for k in _get(node, "foreign_keys"))
    names.extend(_get(k, "name") for k in _get(node, "checks"))
    names.extend(_get(k, "name") for k in dialect.accepted_value_checks(node))
    names.extend(_get(k, "name") for k in _get(node, "indexes"))
    return names


def _schema_names(node):
    names = []
    pk = _get(node, "primary_key")
    if pk is not None:
        names.append(_get(pk, "name"))
    names.extend(_get(k, "name") for k in _get(node, "unique_keys"))
    names.extend(_get(k, "name") for k in _get(node, "indexes"))
    return names


def _name_clashes(entities, dialect, Diagnostic):
    limit = _get(_get(dialect, "capabilities"), "max_identifier_length")
    dialect_name = _get(dialect, "name")
    diagnostics = []
    seen = set()

    def clash(a, b):
        return a.lower() != b.lower() and a[:limit].lower() == b[:limit].lower()

    def report(a, b, node):
        uid = _get(node, "unique_id")
        if (a, b, uid) in seen:
            return
        seen.add((a, b, uid))
        diagnostics.append(Diagnostic(
            "error", "E303",
            "names %s and %s are the same in the first %d characters, which is all %s keeps"
            % (a, b, limit, dialect_name),
            _get(node, "original_file_path"), None, uid))

    by_schema = {}
    for node in entities:
        names = _entity_names(node, dialect)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if clash(a, b):
                    report(a, b, node)
        current = _schema_names(node)
        earlier = by_schema.setdefault(str(_get(node, "schema")).lower(), [])
        for a in earlier:
            for b in current:
                if clash(a, b):
                    report(a, b, node)
        earlier.extend(current)
    return diagnostics


def compile_context(ctx, *, repo_root=None):
    model_compiler = _load("model-compiler", "model_compiler", repo_root)
    dialect_core = _load("dialect-core", "dialect_core", repo_root)
    Diagnostic = model_compiler.Diagnostic

    result = model_compiler.compile_project(ctx.project, ctx.target, repo_root=repo_root)
    manifest = _get(result, "manifest")
    diagnostics = list(_get(result, "diagnostics"))

    if manifest is not None:
        dialect = ctx.dialect
        adapter_type = _get(ctx.target, "type")
        strict = _get(ctx.project, "defaults")["strict_constraints"]
        capabilities = _get(dialect, "capabilities")
        entities = [n for n in _get(manifest, "nodes").values()
                    if _get(n, "resource_type") == "entity"]
        for node in entities:
            path = _get(node, "original_file_path")
            uid = _get(node, "unique_id")
            options = _get(node, "physical").get(adapter_type, {})
            for message in dialect.validate_physical(options):
                diagnostics.append(Diagnostic(
                    "error", "E301", "physical.%s: %s" % (adapter_type, message),
                    path, None, uid))
            resolved = dialect_core.resolve_enforcement(node, capabilities, strict=strict)
            for message in _get(resolved, "errors"):
                diagnostics.append(Diagnostic("error", "E302", message, path, None, uid))
        diagnostics.extend(_name_clashes(entities, dialect, Diagnostic))

    ok = not any(_get(d, "severity") == "error" for d in diagnostics)
    return CompileOutcome(manifest=manifest if ok else None,
                          diagnostics=diagnostics, ok=ok)


def print_diagnostics(diagnostics, stream):
    errors = [d for d in diagnostics if _get(d, "severity") == "error"]
    warnings = [d for d in diagnostics if _get(d, "severity") != "error"]
    for d in errors + warnings:
        stream.write(str(d) + "\n")
    stream.write("%d error(s), %d warning(s)\n" % (len(errors), len(warnings)))


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_parse(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    loader = _load("model-file-loader", "model_file_loader", repo_root)
    model_schema = _load("model-schema", "model_schema", repo_root)
    try:
        docs = loader.load_all(ctx.project, repo_root=repo_root)
    except loader.LoadError as exc:
        print(str(exc))
        print("Parsed 0 model file(s)")
        return 1
    failed = False
    for doc in docs:
        rel_path = _get(_get(doc, "ref"), "rel_path")
        for issue in model_schema.validate(_get(doc, "data")):
            failed = True
            line = loader.line_of(doc, _get(issue, "pointer"))
            print("%s:%s: error E102: %s" % (rel_path, line, _get(issue, "message")))
    print("Parsed %d model file(s)" % len(docs))
    return 1 if failed else 0


def _cmd_compile(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    print_diagnostics(outcome.diagnostics, sys.stdout)
    if not outcome.ok:
        return 1
    manifest_types = _load("manifest-types", "manifest_types", repo_root)
    os.makedirs(ctx.target_dir, exist_ok=True)
    manifest_types.write_manifest(outcome.manifest,
                                  os.path.join(ctx.target_dir, "manifest.json"))
    nodes = list(_get(outcome.manifest, "nodes").values())
    entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")
    relationships = sum(len(_get(n, "foreign_keys")) for n in nodes)
    print("Compiled %d entities, %d sources, %d relationships"
          % (entities, sources, relationships))
    return 0


def _cmd_ls(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stderr)
        return 1
    selector_engine = _load("selector-engine", "selector_engine", repo_root)
    previous = None
    if args.state:
        state_compare = _load("state-compare", "state_compare", repo_root)
        previous = state_compare.load_state(args.state, repo_root=repo_root)
    try:
        selected = selector_engine.select(
            outcome.manifest, _flatten(args.select), _flatten(args.exclude),
            previous=previous, repo_root=repo_root)
    except selector_engine.SelectorError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    nodes = _get(outcome.manifest, "nodes")
    if args.output == "json":
        items = []
        for uid in selected:
            node = nodes[uid]
            items.append({"unique_id": _get(node, "unique_id"),
                          "name": _get(node, "name"),
                          "schema": _get(node, "schema"),
                          "resource_type": _get(node, "resource_type"),
                          "path": _get(node, "original_file_path")})
        print(json.dumps(items, indent=2))
        return 0
    field = {"name": "name", "id": "unique_id", "path": "original_file_path"}[args.output]
    for uid in selected:
        print(_get(nodes[uid], field))
    return 0


def _cmd_lint(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stderr)
        return 1
    fixtures_mod = _load("constraint-fixtures", "constraint_fixtures", repo_root)
    linter = _load("model-linter", "model_linter", repo_root)
    selector_engine = _load("selector-engine", "selector_engine", repo_root)
    manifest = outcome.manifest
    try:
        fixtures = fixtures_mod.load_fixtures(
            ctx.project_dir, _get(ctx.project, "fixture_paths"), manifest)
    except fixtures_mod.FixtureError as exc:
        for message in exc.messages:
            print(message, file=sys.stderr)
        return 3
    try:
        findings = linter.lint(manifest, _get(ctx.project, "lint"), fixtures)
    except linter.LintConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    selected = set(selector_engine.select(
        manifest, _flatten(args.select), _flatten(args.exclude), repo_root=repo_root))
    errors = 0
    warnings = 0
    for finding in findings:
        node = _get(finding, "node")
        if node not in selected:
            continue
        severity = _get(finding, "severity")
        column = _get(finding, "column")
        where = node if column is None else "%s.%s" % (node, column)
        print("%s %s %s: %s" % (severity, _get(finding, "rule"), where,
                                _get(finding, "message")))
        if severity == "error":
            errors += 1
        else:
            warnings += 1
    print("%d error(s), %d warning(s)" % (errors, warnings))
    return 1 if errors else 0


def _cmd_deps(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    package_manager = _load("package-manager", "package_manager", repo_root)
    try:
        installed = package_manager.install(ctx.project, upgrade=args.upgrade,
                                            repo_root=repo_root)
    except package_manager.PackageError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not installed:
        print("No packages to install")
        return 0
    for pkg in installed:
        commit = _get(pkg, "commit")
        suffix = " %s" % commit if commit else ""
        print("Installed %s (%s%s)" % (_get(pkg, "name"), _get(pkg, "kind"), suffix))
    return 0


def _cmd_clean(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    packages_dir = os.path.join(ctx.project_dir,
                                _get(ctx.project, "packages_install_path"))
    for path in (ctx.target_dir, packages_dir):
        if os.path.isdir(path):
            shutil.rmtree(path)
            print("Removed %s" % path)
    return 0


def _cmd_schema(args, repo_root):
    model_schema = _load("model-schema", "model_schema", repo_root)
    print(json.dumps(model_schema.json_schema(), indent=2))
    return 0


_VERBS = {
    "parse": _cmd_parse,
    "compile": _cmd_compile,
    "ls": _cmd_ls,
    "lint": _cmd_lint,
    "deps": _cmd_deps,
    "clean": _cmd_clean,
    "schema": _cmd_schema,
}


def main(argv, *, repo_root=None):
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv))
    except _ParserExit as exc:
        return exc.status
    project_config = _load("project-config", "project_config", repo_root)
    try:
        return _VERBS[args.verb](args, repo_root)
    except project_config.ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
