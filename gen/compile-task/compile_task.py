"""dmt verbs that work on the model alone, and the shared task setup.

Implements ``dmt parse``, ``compile``, ``ls``, ``lint``, ``deps``,
``clean`` and ``schema``, plus the helpers every other task reuses:
``add_common_arguments``, ``build_context``, ``compile_context`` and
``print_diagnostics``.
"""

import argparse
import dataclasses
import importlib.util
import json
import os
import shutil
import sys
from typing import Any

import yaml


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    cur = os.path.dirname(os.path.abspath(__file__))
    parent = os.path.dirname(cur)
    while os.path.basename(cur) != "gen" and parent != cur:
        cur = parent
        parent = os.path.dirname(cur)
    return os.path.dirname(cur)


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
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


def _g(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class Context:
    project: Any = None
    target: Any = None
    dialect: Any = None
    project_dir: str = None
    target_dir: str = None


@dataclasses.dataclass
class CompileOutcome:
    manifest: Any = None
    diagnostics: list = dataclasses.field(default_factory=list)
    ok: bool = False


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def _parse_vars(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise argparse.ArgumentTypeError(f"--vars is not valid YAML: {exc}")
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("--vars must be a YAML mapping")
    return value


def add_common_arguments(parser):
    parser.add_argument(
        "--project-dir", metavar="DIR", default=".",
        help="Directory holding dmt_project.yml (default: the current directory)")
    parser.add_argument(
        "--profiles-dir", metavar="DIR", default=None,
        help="Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project directory, ~/.dmt, then ~/.dbt)")
    parser.add_argument(
        "--target", metavar="NAME", default=None,
        help="Target of the profile to use (default: DMT_TARGET, then the profile's target)")
    parser.add_argument(
        "--vars", metavar="YAML", type=_parse_vars, default=None,
        help="Project variables as a YAML mapping, e.g. '{region: eu}'")
    parser.add_argument(
        "--log-format", choices=["text", "json"], default=None,
        help="Log output format: text or json")
    parser.add_argument(
        "--log-level", metavar="LEVEL", choices=["debug", "info", "warn", "error"],
        default="info",
        help="Lowest log level shown: debug, info, warn or error (default: info)")


def _add_selection(parser):
    parser.add_argument(
        "--select", "-s", metavar="S", nargs="+", action="append", default=None,
        help="Include the nodes these selectors match (repeatable)")
    parser.add_argument(
        "--exclude", metavar="S", nargs="+", action="append", default=None,
        help="Leave out the nodes these selectors match (repeatable)")


def _add_state(parser):
    parser.add_argument(
        "--state", metavar="DIR", default=None,
        help="Directory holding a previous manifest.json, compared by state: selectors")


def _build_parser():
    parser = argparse.ArgumentParser(prog="dmt", allow_abbrev=False)
    sub = parser.add_subparsers(dest="verb", metavar="verb")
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
    p.add_argument(
        "--output", choices=["name", "id", "path", "json"], default="name",
        help="Output format: name (default), id, path or json")

    p = sub.add_parser("lint", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p)

    p = sub.add_parser("deps", allow_abbrev=False)
    add_common_arguments(p)
    p.add_argument(
        "--upgrade", action="store_true",
        help="Ignore package-lock.yml and resolve every package again")

    p = sub.add_parser("clean", allow_abbrev=False)
    add_common_arguments(p)

    sub.add_parser("schema", allow_abbrev=False)
    return parser


def _flat(groups):
    if groups is None:
        return None
    return [value for group in groups for value in group]


# ---------------------------------------------------------------------------
# Shared setup
# ---------------------------------------------------------------------------

def build_context(args, *, needs_target=True, repo_root=None):
    pc = _load("project-config", "project_config", repo_root)
    logging_mod = _load("dmt-logging", "dmt_logging", repo_root)

    project = pc.load_project(os.path.abspath(args.project_dir), cli_vars=args.vars)
    project_dir = os.path.abspath(_g(project, "project_dir"))
    target_dir = os.path.abspath(os.path.join(project_dir, _g(project, "target_path")))

    logging_mod.configure(
        fmt=args.log_format or os.environ.get("DMT_LOG_FORMAT"),
        level=args.log_level,
        stream=sys.stderr,
        log_path=os.path.join(target_dir, "dmt.log"),
    )

    target = None
    dialect = None
    if needs_target:
        registry = _load("dialect-registry", "dialect_registry", repo_root)
        target = pc.load_target(
            project, profiles_dir=args.profiles_dir, target=args.target,
            repo_root=repo_root)
        dialect = registry.get_dialect(
            _g(target, "type"),
            quoting=_g(_g(project, "quoting"), "identifier"),
            repo_root=repo_root)
        defaults = _g(project, "defaults")
        for key in ("schema", "audit_schema"):
            if defaults[key] is None:
                defaults[key] = _g(target, "schema")

    return Context(project=project, target=target, dialect=dialect,
                   project_dir=project_dir, target_dir=target_dir)


def compile_context(ctx, *, repo_root=None):
    mc = _load("model-compiler", "model_compiler", repo_root)
    dc = _load("dialect-core", "dialect_core", repo_root)

    result = mc.compile_project(ctx.project, ctx.target, repo_root=repo_root)
    diagnostics = list(_g(result, "diagnostics"))
    manifest = _g(result, "manifest")

    if manifest is not None:
        adapter = _g(ctx.target, "type")
        strict = bool(_g(ctx.project, "defaults")["strict_constraints"])
        capabilities = _g(ctx.dialect, "capabilities")
        for node in _g(manifest, "nodes").values():
            if _g(node, "resource_type") != "entity":
                continue
            path = _g(node, "original_file_path")
            uid = _g(node, "unique_id")
            options = _g(node, "physical").get(adapter, {})
            for message in ctx.dialect.validate_physical(options):
                diagnostics.append(mc.Diagnostic(
                    "error", "E301", f"physical.{adapter}: {message}",
                    path, None, uid))
            resolved = dc.resolve_enforcement(node, capabilities, strict=strict)
            for message in _g(resolved, "errors"):
                diagnostics.append(mc.Diagnostic(
                    "error", "E302", message, path, None, uid))

    ok = not any(_g(d, "severity") == "error" for d in diagnostics)
    return CompileOutcome(manifest=manifest if ok else None,
                          diagnostics=diagnostics, ok=ok)


def print_diagnostics(diagnostics, stream):
    errors = [d for d in diagnostics if _g(d, "severity") == "error"]
    warnings = [d for d in diagnostics if _g(d, "severity") == "warning"]
    for diag in errors + warnings:
        stream.write(str(diag) + "\n")
    stream.write(f"{len(errors)} error(s), {len(warnings)} warning(s)\n")


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_parse(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    loader = _load("model-file-loader", "model_file_loader", repo_root)
    schema = _load("model-schema", "model_schema", repo_root)
    try:
        docs = loader.load_all(ctx.project, repo_root=repo_root)
    except loader.LoadError as exc:
        print(str(exc))
        return 1
    failed = False
    for doc in docs:
        rel_path = _g(_g(doc, "ref"), "rel_path")
        for issue in schema.validate(_g(doc, "data")):
            line = loader.line_of(doc, _g(issue, "pointer"))
            print(f"{rel_path}:{line}: error E102: {_g(issue, 'message')}")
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
    os.makedirs(ctx.target_dir, exist_ok=True)
    mt.write_manifest(outcome.manifest, os.path.join(ctx.target_dir, "manifest.json"))
    nodes = list(_g(outcome.manifest, "nodes").values())
    entities = sum(1 for n in nodes if _g(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _g(n, "resource_type") == "source")
    relationships = sum(len(_g(n, "foreign_keys")) for n in nodes)
    print(f"Compiled {entities} entities, {sources} sources, {relationships} relationships")
    return 0


def _cmd_ls(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stderr)
        return 1
    se = _load("selector-engine", "selector_engine", repo_root)
    previous = None
    if args.state:
        sc = _load("state-compare", "state_compare", repo_root)
        previous = sc.load_state(args.state, repo_root=repo_root)
    selected = se.select(outcome.manifest, _flat(args.select), _flat(args.exclude),
                         previous=previous, repo_root=repo_root)
    nodes = _g(outcome.manifest, "nodes")
    if args.output == "json":
        rows = []
        for uid in selected:
            node = nodes[uid]
            rows.append({
                "unique_id": _g(node, "unique_id"),
                "name": _g(node, "name"),
                "schema": _g(node, "schema"),
                "resource_type": _g(node, "resource_type"),
                "path": _g(node, "original_file_path"),
            })
        print(json.dumps(rows, indent=2))
        return 0
    field = {"name": "name", "id": "unique_id", "path": "original_file_path"}[args.output]
    for uid in selected:
        print(_g(nodes[uid], field))
    return 0


def _cmd_lint(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stderr)
        return 1
    cf = _load("constraint-fixtures", "constraint_fixtures", repo_root)
    ml = _load("model-linter", "model_linter", repo_root)
    se = _load("selector-engine", "selector_engine", repo_root)
    try:
        fixtures = cf.load_fixtures(ctx.project_dir, _g(ctx.project, "fixture_paths"),
                                    outcome.manifest)
    except cf.FixtureError as exc:
        for message in exc.messages:
            print(message, file=sys.stderr)
        return 3
    selected = set(se.select(outcome.manifest, _flat(args.select), _flat(args.exclude),
                             repo_root=repo_root))
    try:
        findings = ml.lint(outcome.manifest, _g(ctx.project, "lint"), fixtures)
    except ml.LintConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    errors = 0
    warnings = 0
    for finding in findings:
        node = _g(finding, "node")
        if node not in selected:
            continue
        severity = _g(finding, "severity")
        column = _g(finding, "column")
        location = node if column is None else f"{node}.{column}"
        print(f"{severity} {_g(finding, 'rule')} {location}: {_g(finding, 'message')}")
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
        installed = pm.install(ctx.project, upgrade=args.upgrade, repo_root=repo_root)
    except pm.PackageError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not installed:
        print("No packages to install")
    for pkg in installed:
        commit = _g(pkg, "commit")
        suffix = f" {commit}" if commit else ""
        print(f"Installed {_g(pkg, 'name')} ({_g(pkg, 'kind')}{suffix})")
    return 0


def _cmd_clean(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    packages_dir = os.path.abspath(
        os.path.join(ctx.project_dir, _g(ctx.project, "packages_install_path")))
    for path in (ctx.target_dir, packages_dir):
        if os.path.isdir(path):
            shutil.rmtree(path)
            print(f"Removed {path}")
    return 0


def _cmd_schema(args, repo_root):
    ms = _load("model-schema", "model_schema", repo_root)
    print(json.dumps(ms.json_schema(), indent=2))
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
    except SystemExit as exc:
        return 3 if exc.code else 0
    pc = _load("project-config", "project_config", repo_root)
    se = _load("selector-engine", "selector_engine", repo_root)
    try:
        return _VERBS[args.verb](args, repo_root)
    except pc.ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    except se.SelectorError as exc:
        print(str(exc), file=sys.stderr)
        return 3
