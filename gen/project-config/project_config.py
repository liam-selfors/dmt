"""Project Config: loads dmt_project.yml and profiles.yml targets, renders
Jinja configuration text and computes folder-scoped model config."""

import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import jinja2
import yaml


ADAPTER_TYPES = [
    "snowflake",
    "bigquery",
    "redshift",
    "databricks",
    "sqlserver",
    "synapse",
    "fabric",
    "postgres",
    "oracle",
    "duckdb",
]

SECRET_KEYS = (
    "password",
    "private_key",
    "private_key_passphrase",
    "token",
    "client_secret",
    "keyfile_json",
)

PROJECT_KEYS = (
    "name",
    "version",
    "config-version",
    "profile",
    "model-paths",
    "fixture-paths",
    "target-path",
    "packages-install-path",
    "vars",
    "defaults",
    "models",
    "lint",
    "quoting",
    "on-apply-start",
    "on-apply-end",
)

ENFORCEMENT_MODES = ("auto", "native", "informational", "test")
CONSTRAINT_VALIDATION_MODES = ("immediate", "deferred")
FOLDER_CONFIG_KEYS = ("schema", "tags", "subject_area", "owner", "enabled", "enforcement", "meta")

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ConfigError(Exception):
    def __init__(self, message, path=None):
        self.path = path
        self.message = message
        super().__init__(str(self))

    def __str__(self):
        if self.path is None:
            return self.message
        return f"{self.path}: {self.message}"


@dataclass
class ProjectConfig:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
    fixture_paths: list
    target_path: str
    packages_install_path: str
    vars: dict
    cli_vars: dict
    defaults: dict
    models: dict
    lint: dict
    quoting: dict
    on_apply_start: list
    on_apply_end: list


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    here = Path(__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return parent.parent
    return None


def _load_dependency(repo_root, slug, module_name):
    base = None
    if repo_root is not None:
        candidate = Path(repo_root) / "gen" / slug
        if candidate.is_dir():
            base = candidate
    if base is None:
        base = _tool_root() / "gen" / slug
    flat = base / f"{module_name}.py"
    if flat.is_file():
        file_path = flat
        search = None
    else:
        file_path = base / module_name / "__init__.py"
        search = [str(file_path.parent)]
    resolved = os.path.realpath(str(file_path))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file is not None and os.path.realpath(existing_file) == resolved:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, str(file_path), submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Jinja rendering
# ---------------------------------------------------------------------------

def _target_context(target):
    ctx = {k: v for k, v in target.credentials.items() if k not in SECRET_KEYS}
    ctx.update(
        {
            "name": target.target_name,
            "type": target.type,
            "schema": target.schema,
            "database": target.database,
            "threads": target.threads,
            "profile_name": target.profile_name,
        }
    )
    return ctx


def render_text(text, *, project=None, target=None, source_name="<string>"):
    project_vars = project.vars if project is not None else {}
    cli_vars = project.cli_vars if project is not None else {}

    def env_var(name, default=None):
        value = os.environ.get(name)
        if value is not None:
            return value
        if default is not None:
            return default
        raise ConfigError(f"environment variable {name} is not set", source_name)

    def var(name, default=None):
        if name in cli_vars:
            return cli_vars[name]
        if name in project_vars:
            return project_vars[name]
        if default is not None:
            return default
        raise ConfigError(f"undefined var {name}", source_name)

    context = {"env_var": env_var, "var": var}
    if target is not None:
        context["target"] = _target_context(target)

    env = jinja2.Environment(
        undefined=jinja2.StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )
    try:
        return env.from_string(text).render(context)
    except jinja2.TemplateError as exc:
        raise ConfigError(str(exc), source_name) from None


# ---------------------------------------------------------------------------
# dmt_project.yml
# ---------------------------------------------------------------------------

def _parse_yaml(text, path):
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as exc:
        problem = getattr(exc, "problem", None) or str(exc)
        mark = getattr(exc, "problem_mark", None)
        line = mark.line + 1 if mark is not None else "?"
        raise ConfigError(f"invalid YAML: {problem} (line {line})", path) from None


def load_project(project_dir, *, cli_vars=None):
    path = os.path.join(project_dir, "dmt_project.yml")
    if not os.path.isfile(path):
        raise ConfigError(f"no dmt_project.yml found in {project_dir}")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, source_name=path)
    data = _parse_yaml(rendered, path)

    if not isinstance(data, dict):
        raise ConfigError("dmt_project.yml must be a mapping", path)

    name = data.get("name")
    if name is None:
        raise ConfigError("missing required key 'name'", path)
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ConfigError(f"invalid project name {name!r}", path)

    if "config-version" not in data:
        raise ConfigError("missing required key 'config-version'", path)
    if data["config-version"] != 1:
        raise ConfigError(
            f"config-version must be 1, got {data['config-version']!r}", path
        )

    unknown = sorted(str(k) for k in data if k not in PROJECT_KEYS)
    if unknown:
        raise ConfigError(f"unknown key(s): {', '.join(unknown)}", path)

    defaults = {
        "schema": None,
        "enforcement": "auto",
        "strict_constraints": False,
        "audit_schema": None,
        "constraint_validation": "immediate",
    }
    defaults.update(data.get("defaults", {}))
    if defaults["enforcement"] not in ENFORCEMENT_MODES:
        raise ConfigError(
            f"defaults.enforcement must be one of {', '.join(ENFORCEMENT_MODES)}, "
            f"got {defaults['enforcement']!r}",
            path,
        )
    if defaults["constraint_validation"] not in CONSTRAINT_VALIDATION_MODES:
        raise ConfigError(
            "defaults.constraint_validation must be one of "
            f"{', '.join(CONSTRAINT_VALIDATION_MODES)}, "
            f"got {defaults['constraint_validation']!r}",
            path,
        )

    quoting = {"identifier": False}
    quoting.update(data.get("quoting", {}))

    return ProjectConfig(
        name=name,
        version=data.get("version", "0.1.0"),
        project_dir=os.path.abspath(project_dir),
        profile=data.get("profile", name),
        model_paths=data.get("model-paths", ["models"]),
        fixture_paths=data.get("fixture-paths", ["fixtures"]),
        target_path=data.get("target-path", "target"),
        packages_install_path=data.get("packages-install-path", "dmt_packages"),
        vars=data.get("vars", {}),
        cli_vars=dict(cli_vars or {}),
        defaults=defaults,
        models=data.get("models", {}),
        lint=data.get("lint", {}),
        quoting=quoting,
        on_apply_start=data.get("on-apply-start", []),
        on_apply_end=data.get("on-apply-end", []),
    )


# ---------------------------------------------------------------------------
# profiles.yml
# ---------------------------------------------------------------------------

def find_profiles_dir(project_dir, *, profiles_dir=None):
    if profiles_dir is not None:
        if not os.path.isfile(os.path.join(profiles_dir, "profiles.yml")):
            raise ConfigError(f"no profiles.yml found in {profiles_dir}")
        return profiles_dir
    home = Path.home()
    candidates = [
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        str(home / ".dmt"),
        str(home / ".dbt"),
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return candidate
    return None


def load_target(project, *, profiles_dir=None, target=None, repo_root=None):
    directory = find_profiles_dir(project.project_dir, profiles_dir=profiles_dir)
    if directory is None:
        raise ConfigError(
            "no profiles.yml found (searched --profiles-dir, DMT_PROFILES_DIR, "
            f"{project.project_dir}, ~/.dmt, ~/.dbt)"
        )
    path = os.path.join(directory, "profiles.yml")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    rendered = render_text(text, project=project, source_name=path)
    data = yaml.safe_load(rendered) or {}

    profile = data.get(project.profile)
    if not isinstance(profile, dict):
        raise ConfigError(f"profile {project.profile} not found", path)

    target_name = target or os.environ.get("DMT_TARGET") or profile.get("target")
    outputs = profile.get("outputs") or {}
    if target_name is None or not isinstance(outputs.get(target_name), dict):
        raise ConfigError(
            f"target {target_name} not found in profile {project.profile}", path
        )
    output = outputs[target_name]

    credentials = {
        k: v for k, v in output.items() if k not in ("type", "schema", "threads")
    }

    dmt_logging = _load_dependency(repo_root, "dmt-logging", "dmt_logging")
    for key in SECRET_KEYS:
        if key in credentials:
            value = credentials[key]
            if not isinstance(value, str):
                value = json.dumps(value)
            dmt_logging.register_secret(value)

    for required in ("type", "schema"):
        if output.get(required) is None:
            raise ConfigError(
                f"target {target_name} of profile {project.profile} "
                f"is missing '{required}'",
                path,
            )
    if output["type"] not in ADAPTER_TYPES:
        raise ConfigError(
            f"unknown adapter type {output['type']!r}; valid types: "
            f"{', '.join(ADAPTER_TYPES)}",
            path,
        )

    database = None
    for key in ("database", "project", "catalog", "dbname"):
        if output.get(key) is not None:
            database = output[key]
            break

    return TargetConfig(
        profile_name=project.profile,
        target_name=target_name,
        type=output["type"],
        schema=output["schema"],
        database=database,
        threads=output.get("threads", 4),
        credentials=credentials,
    )


# ---------------------------------------------------------------------------
# Folder-scoped config
# ---------------------------------------------------------------------------

def folder_config(project, package, rel_dir):
    path = os.path.join(project.project_dir, "dmt_project.yml")
    result = {}

    def apply(level):
        for raw_key, value in level.items():
            if not str(raw_key).startswith("+"):
                continue
            key = raw_key[1:]
            if key not in FOLDER_CONFIG_KEYS:
                raise ConfigError(f"unknown folder config key {raw_key}", path)
            if key == "tags":
                tags = result.setdefault("tags", [])
                for tag in value:
                    if tag not in tags:
                        tags.append(tag)
            elif key == "meta":
                result.setdefault("meta", {}).update(value)
            else:
                result[key] = value

    segments = rel_dir.split("/") if rel_dir else []
    node = project.models.get(package)
    index = 0
    while isinstance(node, dict):
        apply(node)
        if index == len(segments):
            break
        node = node.get(segments[index])
        index += 1
    return result
