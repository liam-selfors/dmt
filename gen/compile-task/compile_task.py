"""dmt verbs that work on the model alone, and the shared task setup.

Implements ``dmt parse``, ``compile``, ``ls``, ``lint``, ``deps``, ``clean``
and ``schema``, plus the setup every other task reuses: the common flags,
logging configuration, loading the project and target, and compiling the
project for the target with the dialect's physical-option and
strict-enforcement checks.
"""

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

def _get(obj, key):
    """Read ``key`` from a dict or an object attribute."""
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    """The parent of the nearest directory named ``gen`` above this file."""
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root):
    """Load dependency module ``name`` from ``gen/<slug>/``."""
    base = None
    if repo_root is not None:
        base = os.path.join(repo_root, "gen", slug)
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        locations = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", None) or ""
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=locations
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Data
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

_HELP_PROJECT_DIR = "Directory holding dmt_project.yml (default: the current directory)"
_HELP_PROFILES_DIR = (
    "Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project "
    "directory, ~/.dmt, then ~/.dbt)"
)
_HELP_TARGET = "Target of the profile to use (default: DMT_TARGET, then the profile's target)"
_HELP_VARS = "Project variables as a YAML mapping, e.g. '{region: eu}'"
_HELP_LOG_FORMAT = "Log output format: text or json"
_HELP_LOG_LEVEL = "Lowest log level shown: debug, info, warn or error (default: info)"
_HELP_SELECT = "Include the nodes these selectors match (repeatable)"
_HELP_EXCLUDE = "Leave out the nodes these selectors match (repeatable)"
_HELP_STATE = "Directory holding a previous manifest.json, compared by state: selectors"
_HELP_OUTPUT = "Output format: name (default), id, path or json"
_HELP_UPGRADE = "Ignore package-lock.yml and resolve every package again"


def _parse_vars(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise argparse.ArgumentTypeError(f"invalid YAML: {exc}")
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("must be a YAML mapping")
    return value


def add_common_arguments(parser):
    parser.add_argument("--project-dir", metavar="DIR", default=".",
                        help=_HELP_PROJECT_DIR)
    parser.add_argument("--profiles-dir", metavar="DIR", default=None,
                        help=_HELP_PROFILES_DIR)
    parser.add_argument("--target", metavar="NAME", default=None,
                        help=_HELP_TARGET)
    parser.add_argument("--vars", metavar="YAML", type=_parse_vars,
                        default=None, help=_HELP_VARS)
    parser.add_argument("--log-format", choices=["text", "json"],
                        default=None, help=_HELP_LOG_FORMAT)
    parser.add_argument("--log-level", metavar="LEVEL",
                        choices=["debug", "info", "warn", "error"],
                        default="info", help=_HELP_LOG_LEVEL)


def _add_selection(parser):
    parser.add_argument("--select", "-s", metavar="S", nargs="+",
                        action="extend", default=None, help=_HELP_SELECT)
    parser.add_argument("--exclude", metavar="S", nargs="+",
                        action="extend", default=None, help=_HELP_EXCLUDE)


def _add_state(parser):
    parser.add_argument("--state", metavar="DIR", default=None,
                        help=_HELP_STATE)


def _build_parser():
    parser = argparse.ArgumentParser(prog="dmt", allow_abbrev=False)
    sub = parser.add_subparsers(dest="verb", metavar="VERB")
    sub.required = True

    p = sub.add_parser("parse", allow_abbrev=False)
    add_common_arguments(p)

    p = sub.add_parser("compile", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)
    _add_state(p)

    p = sub.add_parser("ls", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)
    _add_state(p)
    p.add_argument("--output", choices=["name", "id", "path", "json"],
                   default="name", help=_HELP_OUTPUT)

    p = sub.add_parser("lint", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)

    p = sub.add_parser("deps", allow_abbrev=False)
    add_common_arguments(p)
    p.add_argument("--upgrade", action="store_true", help=_HELP_UPGRADE)

    p = sub.add_parser("clean", allow_abbrev=False)
    add_common_arguments(p)

    sub.add_parser("schema", allow_abbrev=False)
    return parser


# ---------------------------------------------------------------------------
# Shared setup
# ---------------------------------------------------------------------------

def build_context(args, *, needs_target=True, repo_root=None):
    pc = _load("project-config", "project_config", repo_root)
    dmt_logging = _load("dmt-logging", "dmt_logging", repo_root)

    project_dir = os.path.abspath(args.project_dir)
    project = pc.load_project(project_dir, cli_vars=args.vars)
    target_dir = os.path.join(project_dir, _get(project, "target_path"))
    os.makedirs(target_dir, exist_ok=True)

    dmt_logging.configure(
        fmt=args.log_format or os.environ.get("DMT_LOG_FORMAT"),
        level=args.log_level,
        stream=sys.stderr,
        log_path=os.path.join(target_dir, "dmt.log"),
    )

    target = None
    dialect = None
    if needs_target:
        dr = _load("dialect-registry", "dialect_registry", repo_root)
        target = pc.load_target(project, profiles_dir=args.profiles_dir,
                                target=args.target, repo_root=repo_root)
        dialect = dr.get_dialect(
            _get(target, "type"),
            quoting=_get(project, "quoting")["identifier"],
            repo_root=repo_root,
        )
        defaults = _get(project, "defaults")
        for key in ("schema", "audit_schema"):
            if defaults[key] is None:
                defaults[key] = _get(target, "schema")

    return Context(project=project, target=target, dialect=dialect,
                   project_dir=project_dir, target_dir=target_dir)


def compile_context(ctx, *, repo_root=None):
    mc = _load("model-compiler", "model_compiler", repo_root)
    dc = _load("dialect-core", "dialect_core", repo_root)

    result = mc.compile_project(ctx.project, ctx.target, repo_root=repo_root)
    manifest = _get(result, "manifest")
    diagnostics = list(_get(result, "diagnostics"))

    if manifest is not None:
        adapter = _get(ctx.target, "type")
        strict = _get(ctx.project, "defaults")["strict_constraints"]
        capabilities = _get(ctx.dialect, "capabilities")
        for uid, node in _get(manifest, "nodes").items():
            if _get(node, "resource_type") != "entity":
                continue
            path = _get(node, "original_file_path")
            options = _get(node, "physical").get(adapter, {})
            for message in ctx.dialect.validate_physical(options):
                diagnostics.append(mc.Diagnostic(
                    "error", "E301", f"physical.{adapter}: {message}",
                    path, None, uid))
            resolved = dc.resolve_enforcement(node, capabilities, strict=strict)
            for message in _get(resolved, "errors"):
                diagnostics.append(mc.Diagnostic(
                    "error", "E302", message, path, None, uid))

    ok = not any(_get(d, "severity") == "error" for d in diagnostics)
    return CompileOutcome(manifest=manifest if ok else None,
                          diagnostics=diagnostics, ok=ok)


def print_diagnostics(diagnostics, stream):
    errors = [d for d in diagnostics if _get(d, "severity") == "error"]
    warnings = [d for d in diagnostics if _get(d, "severity") == "warning"]
    for d in errors + warnings:
        stream.write(str(d) + "\n")
    stream.write(f"{len(errors)} error(s), {len(warnings)} warning(s)\n")


def _compiled_manifest(ctx, repo_root):
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stdout)
        return None
    return outcome.manifest


def _select(manifest, args, previous, repo_root):
    se = _load("selector-engine", "selector_engine", repo_root)
    try:
        return se.select(manifest, args.select, args.exclude,
                         previous=previous, repo_root=repo_root)
    except se.SelectorError as exc:
        print(str(exc), file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_parse(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    mfl = _load("model-file-loader", "model_file_loader", repo_root)
    ms = _load("model-schema", "model_schema", repo_root)
    failed = False
    try:
        docs = mfl.load_all(ctx.project, repo_root=repo_root)
    except mfl.LoadError as exc:
        print(str(exc))
        docs = []
        failed = True
    for doc in docs:
        rel_path = _get(_get(doc, "ref"), "rel_path")
        for issue in ms.validate(_get(doc, "data")):
            line = mfl.line_of(doc, _get(issue, "pointer"))
            print(f"{rel_path}:{line}: error E102: {_get(issue, 'message')}")
            failed = True
    print(f"Parsed {len(docs)} model file(s)")
    return 1 if failed else 0


def _cmd_compile(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    print_diagnostics(outcome.diagnostics, sys.stdout)
    if not outcome.ok:
        return 1
    mt = _load("manifest-types", "manifest_types", repo_root)
    mt.write_manifest(outcome.manifest,
                      os.path.join(ctx.target_dir, "manifest.json"))
    nodes = list(_get(outcome.manifest, "nodes").values())
    entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")
    relationships = sum(len(_get(n, "foreign_keys")) for n in nodes)
    print(f"Compiled {entities} entities, {sources} sources, "
          f"{relationships} relationships")
    return 0


def _cmd_ls(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    manifest = _compiled_manifest(ctx, repo_root)
    if manifest is None:
        return 1
    previous = None
    if args.state is not None:
        sc = _load("state-compare", "state_compare", repo_root)
        previous = sc.load_state(args.state, repo_root=repo_root)
    ids = _select(manifest, args, previous, repo_root)
    if ids is None:
        return 3
    nodes = _get(manifest, "nodes")
    if args.output == "json":
        rows = []
        for uid in ids:
            node = nodes[uid]
            rows.append({
                "unique_id": _get(node, "unique_id"),
                "name": _get(node, "name"),
                "schema": _get(node, "schema"),
                "resource_type": _get(node, "resource_type"),
                "path": _get(node, "original_file_path"),
            })
        print(json.dumps(rows, indent=2))
        return 0
    field = {"name": "name", "id": "unique_id",
             "path": "original_file_path"}[args.output]
    for uid in ids:
        print(_get(nodes[uid], field))
    return 0


def _cmd_lint(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    manifest = _compiled_manifest(ctx, repo_root)
    if manifest is None:
        return 1
    cf = _load("constraint-fixtures", "constraint_fixtures", repo_root)
    ml = _load("model-linter", "model_linter", repo_root)
    try:
        fixtures = cf.load_fixtures(ctx.project_dir,
                                    _get(ctx.project, "fixture_paths"),
                                    manifest)
    except cf.FixtureError as exc:
        for message in _get(exc, "messages"):
            print(message, file=sys.stderr)
        return 3
    try:
        findings = ml.lint(manifest, _get(ctx.project, "lint"), fixtures)
    except ml.LintConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    ids = _select(manifest, args, None, repo_root)
    if ids is None:
        return 3
    selected = set(ids)
    errors = 0
    warnings = 0
    for finding in findings:
        node = _get(finding, "node")
        if node not in selected:
            continue
        severity = _get(finding, "severity")
        column = _get(finding, "column")
        where = node if column is None else f"{node}.{column}"
        print(f"{severity} {_get(finding, 'rule')} {where}: "
              f"{_get(finding, 'message')}")
        if severity == "error":
            errors += 1
        else:
            warnings += 1
    print(f"{errors} error(s), {warnings} warning(s)")
    return 1 if errors else 0


def _cmd_deps(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    pm = _load("package-manager", "package_manager", repo_root)
    try:
        installed = pm.install(ctx.project, upgrade=args.upgrade,
                               repo_root=repo_root)
    except pm.PackageError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not installed:
        print("No packages to install")
    for pkg in installed:
        commit = _get(pkg, "commit")
        suffix = "" if commit is None else f" {commit}"
        print(f"Installed {_get(pkg, 'name')} ({_get(pkg, 'kind')}{suffix})")
    return 0


def _cmd_clean(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    packages_dir = os.path.join(ctx.project_dir,
                                _get(ctx.project, "packages_install_path"))
    for path in (ctx.target_dir, packages_dir):
        if os.path.isdir(path):
            shutil.rmtree(path)
            print(f"Removed {path}")
    return 0


def _cmd_schema(args, repo_root):
    ms = _load("model-schema", "model_schema", repo_root)
    print(json.dumps(ms.json_schema(), indent=2))
    return 0


_COMMANDS = {
    "parse": _cmd_parse,
    "compile": _cmd_compile,
    "ls": _cmd_ls,
    "lint": _cmd_lint,
    "deps": _cmd_deps,
    "clean": _cmd_clean,
}


def main(argv, *, repo_root=None):
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv))
    except SystemExit as exc:
        return 0 if exc.code == 0 else 3
    if args.verb == "schema":
        return _cmd_schema(args, repo_root)
    pc = _load("project-config", "project_config", repo_root)
    try:
        return _COMMANDS[args.verb](args, repo_root)
    except pc.ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
