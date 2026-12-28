# hotdocs-criterion: sha256:e82127da88cfd1dc658b47719f52510d487452dc3d3b550b68e76de4e9ec731c
"""AC-REV-009: produced model files are written with template escaping (R-REV-008)."""

import importlib.util
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _catalog(table_description, id_description, note_default, check_expression):
    mt = _manifest_types()
    node = mt.Node(
        unique_id="table.main.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="main",
        source_name=None,
        description=table_description,
        columns=[
            mt.Column(
                name="id",
                type="bigint",
                nullable=False,
                description=id_description,
            ),
            mt.Column(
                name="note",
                type="string",
                nullable=True,
                default=note_default,
            ),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"]),
        checks=[mt.Check(name="ck_note", expression=check_expression)],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.main.t": node},
    )


def _only_text(files):
    assert isinstance(files, dict)
    assert len(files) == 1, files
    key = next(iter(files))
    assert key.replace("\\", "/") == "main/t.yml", key
    return files[key]


def _render(text):
    from jinja2.sandbox import ImmutableSandboxedEnvironment

    env = ImmutableSandboxedEnvironment(keep_trailing_newline=True)
    return env.from_string(text).render()


def _find_entity(data):
    assert isinstance(data, dict), data
    entities = data.get("entities") or []
    matches = [e for e in entities if isinstance(e, dict) and e.get("name") == "t"]
    assert len(matches) == 1, data
    return matches[0]


def _column(entity, name):
    matches = [c for c in entity.get("columns") or [] if isinstance(c, dict) and c.get("name") == name]
    assert len(matches) == 1, entity
    return matches[0]


def test_ac_rev_009_template_escaping():
    import yaml

    catalog = _catalog(
        "Total {{ 7 * 7 }}",
        "a {% b %} c {# d #}",
        "'{{x}}'",
        "note <> '{%'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)
    assert isinstance(text, str)

    assert "Total {{ '{{' }} 7 * 7 }}" in text, text
    assert "a {{ '{%' }} b %} c {{ '{#' }} d #}" in text, text
    assert "'{{ '{{' }}x}}'" in text, text
    assert "note <> '{{ '{%' }}'" in text, text
    assert "{{ 7" not in text, text

    rendered = _render(text)
    data = yaml.safe_load(rendered)
    entity = _find_entity(data)

    assert entity.get("description") == "Total {{ 7 * 7 }}"
    assert _column(entity, "id").get("description") == "a {% b %} c {# d #}"

    default = _column(entity, "note").get("default")
    if isinstance(default, dict):
        default = default.get("sql")
    assert default == "'{{x}}'", default

    expressions = [
        c.get("expression") for c in entity.get("checks") or [] if isinstance(c, dict)
    ]
    assert "note <> '{%'" in expressions, entity


def test_ac_rev_009_plain_catalog_text_unchanged():
    import yaml

    catalog = _catalog(
        "Total of seven times seven",
        "a b c d",
        "'x'",
        "note <> 'y'",
    )
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=True)
    text = _only_text(files)
    assert isinstance(text, str)

    # No escape was added: the text holds no template delimiters at all,
    # so it is exactly the plain serialization and renders to itself.
    assert "{{" not in text, text
    assert "{%" not in text, text
    assert "{#" not in text, text
    assert _render(text) == text

    entity = _find_entity(yaml.safe_load(text))
    assert entity.get("description") == "Total of seven times seven"
    assert _column(entity, "id").get("description") == "a b c d"


def test_ac_rev_009_escaped_text_renders_to_plain_serialization():
    # Rendering the escaped file gives exactly the unescaped serialization:
    # the escape is applied once to the whole text and adds nothing else.
    catalog = _catalog(
        "Total {{ 7 * 7 }}",
        "a {% b %} c {# d #}",
        "'{{x}}'",
        "note <> '{%'",
    )
    text = _only_text(reverse_engineer.to_model_files(catalog, keep_constraint_names=True))
    rendered = _render(text)
    assert "Total {{ 7 * 7 }}" in rendered
    assert "a {% b %} c {# d #}" in rendered
    assert "{{ '{{' }}" not in rendered
    assert "{{ '{%' }}" not in rendered
    assert "{{ '{#' }}" not in rendered