"""Exercise target selection, response validation, and partial diagnostics."""

import pytest

from apache_aiops.config import TargetConfig, load_config

TARGET = {"name": "lab"}


@pytest.mark.parametrize(
    "bad",
    [
        {"apachectl_bin": "-bad"},
        {"timeout": 0},
        {"status_url": "file:///x"},
        {"probe_url": "http://user:pwd@host"},
        {"access_log": "relative"},
    ],
)
def test_invalid_configuration_is_rejected(bad):
    with pytest.raises(ValueError):
        TargetConfig(**{**TARGET, **bad})


def test_config_selection_and_missing_targets(tmp_path):
    import json

    path = tmp_path / "lab.yaml"
    with pytest.raises(FileNotFoundError):
        load_config(path)
    path.write_text("targets: invalid")
    with pytest.raises(ValueError):
        load_config(path)
    path.write_text("targets: []")
    with pytest.raises(ValueError):
        load_config(path).get_target()
    path.write_text(json.dumps({"targets": [TARGET, {**TARGET, "name": "other"}]}))
    cfg = load_config(path)
    assert cfg.get_target().name == "lab"
    assert cfg.get_target("other").name == "other"
    with pytest.raises(KeyError):
        cfg.get_target("unknown")


def _connection(*, http=200, version="Server version: Apache/2.4", status="BusyWorkers: 0", **kw):
    import subprocess

    import httpx

    from apache_aiops.connection import ApacheConnection

    def run(argv, **options):
        assert options["check"] is False and options["capture_output"]
        responses = {"-v": version, "configtest": "Syntax OK", "-S": "vhosts", "-M": "modules"}
        assert len(argv) == 2 and argv[0] == "apachectl"
        return subprocess.CompletedProcess(argv, 0, responses[argv[1]], "")

    def get(req):
        assert req.method == "GET" and req.url.host == "lab.test"
        if req.url.path == "/status":
            if isinstance(status, Exception):
                raise status
            return (
                httpx.Response(200, text=status)
                if isinstance(status, str)
                else httpx.Response(status)
            )
        assert req.url.path == "/probe"
        if isinstance(http, Exception):
            raise http
        return httpx.Response(http)

    return ApacheConnection(
        TargetConfig(
            "lab",
            probe_url="https://lab.test/probe",
            status_url="https://lab.test/status?auto",
            **kw,
        ),
        runner=run,
        client=httpx.Client(transport=httpx.MockTransport(get)),
    )


@pytest.mark.parametrize("version", ["", "  ", "Apache" * 2100])
@pytest.mark.parametrize("http", [200, 503])
def test_incomplete_command_evidence_never_certifies_service(version, http):
    from apache_aiops.ops.httpd import diagnose

    result = diagnose(_connection(version=version, http=http))
    assert not result["complete"]
    assert result["healthy"] is (False if http == 503 else None)
    assert "version" in result["failedProbes"] + result["truncatedProbes"]


def test_healthy_requires_positive_http_and_successful_commands():
    from apache_aiops.ops.httpd import diagnose

    out = diagnose(_connection())
    assert out["healthy"] and out["complete"] and not out["failedProbes"]


@pytest.mark.parametrize(
    "failure,reason",
    [("ConnectTimeout", "connect"), ("ReadTimeout", "timed out"), ("ReadError", "ReadError")],
)
def test_http_exceptions_surface_alongside_available_evidence(failure, reason):
    import httpx

    from apache_aiops.connection import ApacheCommandError
    from apache_aiops.ops.httpd import diagnose

    error = getattr(httpx, failure)("lost")
    conn = _connection(http=error, status=error)
    with pytest.raises(ApacheCommandError, match="status probe"):
        conn.server_status()
    result = diagnose(conn)
    assert result["healthy"] is None and not result["complete"]
    assert result["failedProbes"] == ["http"]
    assert reason in result["probes"]["http"]["error"]
    assert result["probes"]["config"]["data"]["output"] == "Syntax OK"


@pytest.mark.parametrize("status", [302, 403, 503, "", "<html>login</html>", "Unknown: 0"])
def test_only_mod_status_auto_data_is_accepted(status):
    from apache_aiops.connection import ApacheCommandError

    with pytest.raises(ApacheCommandError):
        _connection(status=status).server_status()


@pytest.mark.parametrize("size,cut", [(16384, False), (16385, True)])
def test_mod_status_limits_and_ignored_lines(size, cut):
    result = _connection(status="BusyWorkers: 0\n".ljust(size, "x")).server_status()
    assert result["fields"] == {"BusyWorkers": "0"} and result["truncated"] is cut


def test_log_boundaries_and_unconfigured_features(tmp_path):
    from apache_aiops.connection import ApacheConnection

    conn = ApacheConnection(TargetConfig("lab"))
    for name in ("error_log", "access_status", "probe", "server_status"):
        with pytest.raises(ValueError, match="configured"):
            getattr(conn, name)()
    path = tmp_path / "error.log"
    path.write_text("x" * 801 + "\n")
    conn = _connection(error_log=str(path), access_log=str(path))
    assert conn.error_log()["items"] == [{"line": "x" * 800 + "…"}]
    for call, upper in [(conn.error_log, 200), (conn.access_status, 500)]:
        for bad in (0, upper + 1):
            with pytest.raises(ValueError, match="limit"):
                call(bad)
    result = conn.access_status()
    assert result["unparsedLines"] == 1 and result["sampleParseComplete"] is False


@pytest.mark.parametrize("args", [("-v",), ("graceful",)])
@pytest.mark.parametrize("mode", ["missing", "timeout", "exit"])
def test_local_command_failure_classification(args, mode):
    import subprocess

    from apache_aiops.connection import (
        ApacheCommandError,
        ApacheConnection,
        ApacheWriteUncertainError,
    )

    def runner(argv, **kw):
        assert argv == ["apachectl", *args]
        if mode == "missing":
            raise FileNotFoundError
        if mode == "timeout":
            raise subprocess.TimeoutExpired(argv, 10)
        return subprocess.CompletedProcess(argv, 1, "", "failure")

    conn = ApacheConnection(TargetConfig("lab"), runner=runner)
    with pytest.raises(ApacheCommandError) as error:
        if args == ("graceful",):
            conn.graceful()
        else:
            conn.command(*args)
    assert isinstance(error.value, ApacheWriteUncertainError) == (
        mode != "missing" and args == ("graceful",)
    )


def test_graceful_preview_and_failed_postcheck_through_governed_cli(monkeypatch, tmp_path):
    import httpx
    from typer.testing import CliRunner

    from apache_aiops.cli import app
    from apache_aiops.governance.audit import reset_engine
    from apache_aiops.mcp_server.tools import httpd

    monkeypatch.setenv("APACHE_AIOPS_HOME", str(tmp_path))
    calls = []
    conn = _connection()

    def probe():
        if calls:
            raise httpx.ReadTimeout("lost")
        return {"healthy": True}

    monkeypatch.setattr(conn, "probe", probe)
    monkeypatch.setattr(conn, "graceful", lambda: calls.append(1) or {"output": "accepted"})
    monkeypatch.setattr(httpd, "_get_connection", lambda target=None: conn)
    reset_engine()
    try:
        runner = CliRunner()
        assert runner.invoke(app, ["graceful-reload", "--dry-run"]).exit_code == 0 and not calls
        assert runner.invoke(app, ["graceful-reload"], input="y\nn\n").exit_code != 0 and not calls
        assert runner.invoke(app, ["graceful-reload"], input="y\ny\n").exit_code == 2
        assert calls == [1]
    finally:
        reset_engine()


def test_status_code_without_probe_verdict_is_incomplete(monkeypatch):
    from apache_aiops.ops import httpd

    conn = _connection()
    monkeypatch.setattr(conn, "probe", lambda: {"statusCode": 200})
    result = httpd.diagnose(conn)
    assert result["failedProbes"] == ["http"]
    assert not result["complete"] and result["healthy"] is None
    assert result["probes"]["http"]["data"] == {"statusCode": 200}
