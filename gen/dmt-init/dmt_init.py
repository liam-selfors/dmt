"""dmt init: scaffold a new dmt project directory."""

import os
import re
import sys

USAGE = "usage: dmt init NAME [--adapter TYPE] [--dir DIR]"

_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

ADAPTER_KEYS = {
    "duckdb": [],
    "postgres": ["host", "port", "user", "password", "dbname", "sslmode"],
    "redshift": ["host", "port", "user", "password", "dbname"],
    "snowflake": ["account", "user", "password", "role", "warehouse", "database"],
    "bigquery": ["project", "location", "method", "keyfile"],
    "databricks": ["host", "http_path", "token", "catalog"],
    "sqlserver": ["server", "port", "database", "user", "password", "driver"],
    "synapse": ["server", "port", "database", "user", "password", "driver"],
    "fabric": ["server", "port", "database", "user", "password", "driver"],
    "oracle": ["user", "password", "dsn"],
}

SECRET_KEYS = {"password", "token", "client_secret", "private_key_passphrase"}

FILES = [
    ".gitignore",
    "README.md",
    "dmt_project.yml",
    "models/example.yml",
    "profiles.yml",
]

_VALUE_FLAGS = {"--adapter": "adapter", "--dir": "dir"}


def _project_yml(name):
    return (
        "name: %s\n"
        'version: "0.1.0"\n'
        "config-version: 1\n"
        "profile: %s\n"
        'model-paths: ["models"]\n'
    ) % (name, name)


def _example_yml():
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: A customer who places orders.\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: string(320)\n"
        "        nullable: false\n"
        "        unique: true\n"
        "      - name: created_at\n"
        "        type: timestamp_tz\n"
        "        default: current_timestamp\n"
        "  - name: orders\n"
        "    description: An order placed by a customer.\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "        references: \"ref('customer')\"\n"
        "      - name: amount\n"
        "        type: decimal(12,2)\n"
        "        checks:\n"
        '          - "amount >= 0"\n'
    )


def _profiles_yml(name, adapter):
    lines = [
        "%s:" % name,
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: %s" % adapter,
    ]
    if adapter == "duckdb":
        lines.append("      path: %s.duckdb" % name)
        lines.append("      schema: main")
    else:
        lines.append("      schema: %s" % name)
        for key in ADAPTER_KEYS[adapter]:
            if key in SECRET_KEYS:
                value = "\"{{ env_var('DMT_%s') }}\"" % key.upper()
            else:
                value = "<%s>" % key
            lines.append("      # %s: %s" % (key, value))
    return "\n".join(lines) + "\n"


def _gitignore():
    return "target/\ndmt_packages/\n*.duckdb\n*.duckdb.wal\n"


def _readme(name):
    return (
        "# %s\n"
        "\n"
        "A dmt project.\n"
        "\n"
        "## Commands\n"
        "\n"
        "```\n"
        "dmt debug\n"
        "dmt compile\n"
        "dmt plan\n"
        "dmt apply\n"
        "dmt test\n"
        "dmt docs generate\n"
        "```\n"
    ) % name


def _contents(name, adapter):
    return {
        ".gitignore": _gitignore(),
        "README.md": _readme(name),
        "dmt_project.yml": _project_yml(name),
        "models/example.yml": _example_yml(),
        "profiles.yml": _profiles_yml(name, adapter),
    }


def scaffold(name, directory, adapter="duckdb"):
    contents = _contents(name, adapter)
    os.makedirs(directory, exist_ok=True)
    created = []
    for rel in FILES:
        path = os.path.join(directory, *rel.split("/"))
        if os.path.exists(path):
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(contents[rel])
        created.append(rel)
    return sorted(created)


def _usage():
    print(USAGE, file=sys.stderr)
    return 3


def main(argv, *, repo_root=None):
    args = list(argv[1:])
    opts = {"adapter": "duckdb", "dir": None}
    name = None
    i = 0
    while i < len(args):
        tok = args[i]
        if tok.startswith("-"):
            flag, eq, value = tok.partition("=")
            if flag not in _VALUE_FLAGS:
                return _usage()
            if not eq:
                if i + 1 >= len(args):
                    return _usage()
                i += 1
                value = args[i]
            opts[_VALUE_FLAGS[flag]] = value
        else:
            if name is not None:
                return _usage()
            name = tok
        i += 1
    if name is None or not _NAME_RE.match(name):
        return _usage()
    adapter = opts["adapter"]
    if adapter not in ADAPTER_KEYS:
        return _usage()
    directory = opts["dir"] if opts["dir"] is not None else os.path.join(".", name)
    created = set(scaffold(name, directory, adapter))
    for rel in FILES:
        if rel in created:
            print("Created %s" % rel)
        else:
            print("Skipped %s (exists)" % rel)
    print("")
    print("Next steps:")
    print("  cd %s" % directory)
    print("  dmt debug")
    print("  dmt plan")
    return 0
