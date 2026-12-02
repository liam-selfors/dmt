"""Connectors: open a warehouse connection per adapter type behind one uniform interface."""

import importlib
import importlib.util
import math
import os
import sys
import time

__all__ = ["connect", "driver_for", "Connection", "ConnectionFailed", "QueryError"]


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class ConnectionFailed(Exception):
    """Raised when a connection to a target cannot be opened."""


class QueryError(Exception):
    """Raised when a statement fails on the warehouse."""

    def __init__(self, sql, message):
        super().__init__(message)
        self.sql = sql
        self.message = message

    def __str__(self):
        return self.message


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------


def _tool_root():
    current = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _load_dep(repo_root, slug, mod_name):
    directory = os.path.join(repo_root, "gen", slug) if repo_root else None
    if directory is None or not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(directory, mod_name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(directory, mod_name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(mod_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        mod_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


# ---------------------------------------------------------------------------
# Drivers
# ---------------------------------------------------------------------------

_DRIVERS = {
    "duckdb": ("duckdb", "duckdb"),
    "postgres": ("psycopg", "psycopg"),
    "redshift": ("redshift_connector", "redshift_connector"),
    "snowflake": ("snowflake.connector", "snowflake-connector-python"),
    "bigquery": ("google.cloud.bigquery", "google-cloud-bigquery"),
    "databricks": ("databricks.sql", "databricks-sql-connector"),
    "sqlserver": ("pyodbc", "pyodbc"),
    "synapse": ("pyodbc", "pyodbc"),
    "fabric": ("pyodbc", "pyodbc"),
    "oracle": ("oracledb", "oracledb"),
}


def driver_for(adapter_type):
    """Return the pip package name of an adapter's driver."""
    if adapter_type not in _DRIVERS:
        raise ValueError(f"unknown adapter type: {adapter_type}")
    return _DRIVERS[adapter_type][1]


def _present(**kwargs):
    return {key: value for key, value in kwargs.items() if value is not None}


def _yes_no(flag):
    return "yes" if flag else "no"


def _ms(seconds):
    return int(round(seconds * 1000))


def _required_keys(adapter, creds):
    if adapter == "postgres":
        return [] if creds.get("dsn") else ["host"]
    if adapter == "redshift":
        return ["cluster_identifier", "db_user"] if creds.get("iam") else ["host"]
    if adapter == "snowflake":
        return ["account", "user"]
    if adapter == "bigquery":
        method = creds.get("method", "oauth")
        if method == "service-account":
            return ["keyfile"]
        if method == "service-account-json":
            return ["keyfile_json"]
        return []
    if adapter == "databricks":
        return ["host", "http_path"]
    if adapter in ("sqlserver", "synapse", "fabric"):
        return ["server"]
    if adapter == "oracle":
        keys = ["user", "password"]
        return keys if creds.get("dsn") else keys + ["host", "service_name"]
    return []


def _connect_duckdb(driver, c, db, timeout):
    raw = driver.connect(
        database=c.get("path") or ":memory:", read_only=bool(c.get("read_only"))
    )
    for ext in c.get("extensions") or []:
        raw.execute(f"INSTALL {ext}")
        raw.execute(f"LOAD {ext}")
    return raw


def _connect_postgres(driver, c, db, timeout):
    if c.get("dsn"):
        return driver.connect(
            c["dsn"], application_name="dmt", connect_timeout=timeout, autocommit=True
        )
    return driver.connect(
        **_present(
            host=c.get("host"),
            port=c.get("port", 5432),
            user=c.get("user"),
            password=c.get("password"),
            dbname=db,
            sslmode=c.get("sslmode"),
            application_name="dmt",
            connect_timeout=timeout,
            autocommit=True,
        )
    )


def _connect_redshift(driver, c, db, timeout):
    if c.get("iam"):
        return driver.connect(
            **_present(
                iam=True,
                cluster_identifier=c.get("cluster_identifier"),
                db_user=c.get("db_user"),
                region=c.get("region"),
                profile=c.get("profile"),
                database=db,
                timeout=timeout,
            )
        )
    return driver.connect(
        **_present(
            host=c.get("host"),
            port=c.get("port", 5439),
            user=c.get("user"),
            password=c.get("password"),
            database=db,
            timeout=timeout,
        )
    )


def _connect_snowflake(driver, c, db, timeout):
    session = {"QUERY_TAG": "dmt"}
    if c.get("lock_timeout") is not None:
        session["LOCK_TIMEOUT"] = math.ceil(c["lock_timeout"])
    if c.get("statement_timeout") is not None:
        session["STATEMENT_TIMEOUT_IN_SECONDS"] = math.ceil(c["statement_timeout"])
    return driver.connect(
        **_present(
            account=c.get("account"),
            user=c.get("user"),
            password=c.get("password"),
            private_key_file=c.get("private_key_path"),
            private_key_file_pwd=c.get("private_key_passphrase"),
            authenticator=c.get("authenticator"),
            role=c.get("role"),
            warehouse=c.get("warehouse"),
            database=db,
            login_timeout=timeout,
            autocommit=True,
            session_parameters=session,
        )
    )


def _connect_bigquery(driver, c, db, timeout):
    client = driver.Client
    kwargs = {"project": c.get("project"), "location": c.get("location")}
    method = c.get("method", "oauth")
    if method == "service-account":
        return client.from_service_account_json(c["keyfile"], **kwargs)
    if method == "service-account-json":
        return client.from_service_account_info(c["keyfile_json"], **kwargs)
    return client(**kwargs)


def _connect_databricks(driver, c, db, timeout):
    return driver.connect(
        **_present(
            server_hostname=c.get("host"),
            http_path=c.get("http_path"),
            access_token=c.get("token"),
            client_id=c.get("client_id"),
            client_secret=c.get("client_secret"),
            catalog=db,
        )
    )


def _connect_pyodbc(driver, c, db, timeout):
    parts = [
        "DRIVER={" + str(c.get("driver", "ODBC Driver 18 for SQL Server")) + "}",
        f"SERVER={c['server']},{c.get('port', 1433)}",
        f"DATABASE={db}",
        f"Encrypt={_yes_no(c.get('encrypt', True))}",
        f"TrustServerCertificate={_yes_no(c.get('trust_cert', False))}",
    ]
    auth = c.get("authentication")
    if auth is None:
        parts += [f"UID={c.get('user')}", f"PWD={c.get('password')}"]
    else:
        parts.append(f"Authentication={auth}")
        if auth == "ActiveDirectoryServicePrincipal":
            parts += [f"UID={c.get('client_id')}", f"PWD={c.get('client_secret')}"]
    return driver.connect(";".join(parts), timeout=timeout)


def _connect_oracle(driver, c, db, timeout):
    dsn = c.get("dsn") or f"{c['host']}:{c.get('port', 1521)}/{c['service_name']}"
    return driver.connect(
        user=c.get("user"),
        password=c.get("password"),
        dsn=dsn,
        tcp_connect_timeout=timeout,
    )


_CONNECTORS = {
    "duckdb": _connect_duckdb,
    "postgres": _connect_postgres,
    "redshift": _connect_redshift,
    "snowflake": _connect_snowflake,
    "bigquery": _connect_bigquery,
    "databricks": _connect_databricks,
    "sqlserver": _connect_pyodbc,
    "synapse": _connect_pyodbc,
    "fabric": _connect_pyodbc,
    "oracle": _connect_oracle,
}


# ---------------------------------------------------------------------------
# Session timeouts
# ---------------------------------------------------------------------------


def _noop(conn, value):
    return None


def _set_raw(attr, convert):
    def apply(conn, value):
        setattr(conn._raw, attr, convert(value))

    return apply


def _run_sql(template, convert):
    def apply(conn, value):
        conn.execute(template.format(convert(value)))

    return apply


_TIMEOUTS = {
    "postgres": {
        "lock_timeout": _run_sql("SET lock_timeout = {}", _ms),
        "statement_timeout": _run_sql("SET statement_timeout = {}", _ms),
    },
    "redshift": {
        "lock_timeout": None,
        "statement_timeout": _run_sql("SET statement_timeout TO {}", _ms),
    },
    "snowflake": {"lock_timeout": _noop, "statement_timeout": _noop},
    "sqlserver": {
        "lock_timeout": _run_sql("SET LOCK_TIMEOUT {}", _ms),
        "statement_timeout": _set_raw("timeout", math.ceil),
    },
    "synapse": {"lock_timeout": None, "statement_timeout": _set_raw("timeout", math.ceil)},
    "fabric": {"lock_timeout": None, "statement_timeout": _set_raw("timeout", math.ceil)},
    "oracle": {
        "lock_timeout": _run_sql("ALTER SESSION SET DDL_LOCK_TIMEOUT = {}", math.ceil),
        "statement_timeout": _set_raw("call_timeout", _ms),
    },
    "duckdb": {"lock_timeout": None, "statement_timeout": None},
    "bigquery": {"lock_timeout": None, "statement_timeout": None},
    "databricks": {"lock_timeout": None, "statement_timeout": None},
}

_TIMEOUT_KEYS = ("lock_timeout", "statement_timeout")


def _positive_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


# ---------------------------------------------------------------------------
# Placeholders and transactions
# ---------------------------------------------------------------------------

_PLACEHOLDERS = {
    "duckdb": lambda n: "?",
    "sqlserver": lambda n: "?",
    "synapse": lambda n: "?",
    "fabric": lambda n: "?",
    "postgres": lambda n: "%s",
    "redshift": lambda n: "%s",
    "snowflake": lambda n: "%s",
    "oracle": lambda n: f":{n + 1}",
    "bigquery": lambda n: f"@p{n}",
    "databricks": lambda n: f":p{n}",
}

_TXN = {
    "postgres": "attr",
    "redshift": "attr",
    "databricks": "attr",
    "sqlserver": "attr",
    "synapse": "attr",
    "fabric": "attr",
    "oracle": "attr",
    "snowflake": "method",
    "duckdb": "duckdb",
    "bigquery": "none",
}


def _translate(sql, placeholder):
    out = []
    quote = None
    index = 0
    for ch in sql:
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "?":
            out.append(placeholder(index))
            index += 1
            continue
        out.append(ch)
    return "".join(out)


def _bq_type(value):
    if isinstance(value, bool):
        return "BOOL"
    if isinstance(value, int):
        return "INT64"
    if isinstance(value, float):
        return "FLOAT64"
    return "STRING"


# ---------------------------------------------------------------------------
# Connection
# ---------------------------------------------------------------------------


class Connection:
    """A uniform wrapper over one driver connection."""

    def __init__(self, raw, adapter_type, driver, log_module):
        self._raw = raw
        self.adapter_type = adapter_type
        self._driver = driver
        self._log = log_module
        self._txn = _TXN[adapter_type]

    # -- statements ---------------------------------------------------------

    def execute(self, sql, params=None):
        self._run(sql, params, False)

    def query(self, sql, params=None):
        return self._run(sql, params, True)

    def _run(self, sql, params, fetch):
        text = sql if params is None else _translate(sql, _PLACEHOLDERS[self.adapter_type])
        start = time.monotonic()
        try:
            result = self._dispatch(text, params, fetch)
        except Exception as exc:
            self._log_run(sql, start)
            message = self._log.redact(str(exc))
            self._log.log(
                "debug", "sql.error", message, adapter=self.adapter_type, sql=sql
            )
            raise QueryError(sql, message) from None
        self._log_run(sql, start)
        return result

    def _log_run(self, sql, start):
        duration_ms = int((time.monotonic() - start) * 1000)
        self._log.log(
            "debug", "sql.run", sql, adapter=self.adapter_type, sql=sql, duration_ms=duration_ms
        )

    def _dispatch(self, text, params, fetch):
        if self.adapter_type == "bigquery":
            return self._dispatch_bigquery(text, params, fetch)
        cursor = self._raw if self.adapter_type == "duckdb" else self._raw.cursor()
        if params is None:
            cursor.execute(text)
        elif self.adapter_type == "databricks":
            cursor.execute(text, {f"p{i}": value for i, value in enumerate(params)})
        else:
            cursor.execute(text, list(params))
        if not fetch:
            return None
        columns = [str(desc[0]).lower() for desc in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def _dispatch_bigquery(self, text, params, fetch):
        if params is None:
            job = self._raw.query(text)
        else:
            config = self._driver.QueryJobConfig(
                query_parameters=[
                    self._driver.ScalarQueryParameter(f"p{i}", _bq_type(value), value)
                    for i, value in enumerate(params)
                ]
            )
            job = self._raw.query(text, job_config=config)
        rows = job.result()
        if not fetch:
            return None
        return [{str(key).lower(): value for key, value in row.items()} for row in rows]

    # -- transactions -------------------------------------------------------

    def _autocommit(self, on):
        if self._txn == "attr":
            self._raw.autocommit = on
        elif self._txn == "method":
            self._raw.autocommit(on)

    def begin(self):
        if self._txn == "duckdb":
            self._raw.begin()
        self._autocommit(False)

    def commit(self):
        self._finish("commit")

    def rollback(self):
        self._finish("rollback")

    def _finish(self, name):
        if self._txn != "none":
            getattr(self._raw, name)()
        self._autocommit(True)

    # -- lifecycle ----------------------------------------------------------

    def close(self):
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


# ---------------------------------------------------------------------------
# connect
# ---------------------------------------------------------------------------


def _open(adapter, driver, creds, db, log_module):
    raw = _CONNECTORS[adapter](driver, creds, db, creds.get("connect_timeout"))
    conn = Connection(raw, adapter, driver, log_module)
    conn._autocommit(True)
    for key in _TIMEOUT_KEYS:
        value = creds.get(key)
        if value is None:
            continue
        action = _TIMEOUTS[adapter][key]
        if action is None:
            log_module.log(
                "warn",
                "connect.timeout_unsupported",
                f"{key} is not supported on {adapter}; ignored",
                adapter=adapter,
                key=key,
            )
        else:
            action(conn, value)
    return conn


def connect(target, *, repo_root=None):
    """Open a Connection to the target's warehouse."""
    log_module = _load_dep(repo_root, "dmt-logging", "dmt_logging")
    adapter = _get(target, "type")
    package = driver_for(adapter)
    module_name = _DRIVERS[adapter][0]
    creds = dict(_get(target, "credentials") or {})
    db = _get(target, "database")

    for key in _required_keys(adapter, creds):
        if creds.get(key) is None:
            raise ConnectionFailed(f"{adapter} target is missing required key '{key}'")
    for key in _TIMEOUT_KEYS:
        value = creds.get(key)
        if value is not None and not _positive_number(value):
            raise ConnectionFailed(f"{key} must be a positive number of seconds")

    try:
        driver = importlib.import_module(module_name)
    except ImportError:
        raise ConnectionFailed(f"install {package} to use the {adapter} adapter") from None

    retries = creds.get("connect_retries", 1)
    attempt = 0
    while True:
        try:
            return _open(adapter, driver, creds, db, log_module)
        except Exception as exc:
            if attempt >= retries:
                raise ConnectionFailed(log_module.redact(str(exc))) from None
            time.sleep(2 ** attempt)
            attempt += 1
