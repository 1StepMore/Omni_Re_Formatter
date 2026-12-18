"""Transport-level regression for ORF #101: one failed tool call must not kill the session.

#101 (2026-11-25): in the MCP matrix run, one cell timed out at the CLI
(``CLI_TIMEOUT``) and the *server connection* died; every following cell
then failed instantly with ``ClosedResourceError`` / ``McpError:
Connection closed`` / ``EMPTY_OUTPUT``.

The earlier unit-level checks called ``_on_call_tool`` in-process and
asserted ``isError``; they never proved that the **same MCP session** is
still usable after a failure. These tests drive a real mcp 2.x
client/server pair over in-memory streams and assert exactly that:

* a tool that raises is reported as ``isError=True`` with the exception
  name in the text, and the next ``ping`` on the same session succeeds;
* a CLI timeout is reported as the structured ``CLI_TIMEOUT`` payload, and
  the next ``ping`` on the same session succeeds.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

# Ensure the sub-repo src is importable when pytest is invoked from anywhere.
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))


def _text(result) -> str:
    """Concatenate the text blocks of a CallToolResult."""
    return "".join(
        block.text for block in result.content if getattr(block, "type", None) == "text"
    )


@asynccontextmanager
async def _connected_session(server):
    """Run ``server`` and yield an initialized ClientSession over memory streams.

    This is the transport layer, not a direct ``_on_call_tool`` call: a
    failure that escapes the tool handler and tears down the connection
    shows up here as a broken session on the next request.
    """
    from mcp import ClientSession
    from mcp.server.lowlevel.server import InitializationOptions
    from mcp.shared.memory import create_client_server_memory_streams

    async with create_client_server_memory_streams() as (
        client_streams,
        server_streams,
    ):
        client_read, client_write = client_streams
        server_read, server_write = server_streams
        init_options = InitializationOptions(
            server_name="orf-mcp-test",
            server_version="0.0.0",
            capabilities=server.get_capabilities(),
        )
        server_task = asyncio.create_task(
            server.run(server_read, server_write, init_options, raise_exceptions=False)
        )
        try:
            async with ClientSession(client_read, client_write) as session:
                await session.initialize()
                yield session
        finally:
            server_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await server_task


async def test_tool_exception_is_isolated_to_one_call(monkeypatch):
    """A raising tool returns isError=True; the same session still answers ping."""
    from orf.mcp import server as srv

    def _boom(**_kwargs):
        raise RuntimeError("boom-101")

    monkeypatch.setitem(srv._TOOL_DISPATCH, "get_capabilities", _boom)

    async with _connected_session(srv.server) as session:
        failed = await session.call_tool("get_capabilities", {})

        assert failed.is_error is True
        failed_text = _text(failed)
        assert "RuntimeError" in failed_text, failed_text
        assert "boom-101" in failed_text, failed_text

        # #101 judgement: the very next call on the SAME session must work.
        ok = await session.call_tool("ping", {})
        assert ok.is_error is False, _text(ok)
        assert json.loads(_text(ok))["success"] is True


async def test_cli_timeout_does_not_break_later_calls(monkeypatch, tmp_path):
    """A CLI timeout returns the typed payload; the next call on the session works."""
    from orf.mcp import common
    from orf.mcp import server as srv
    from orf.mcp._errors import CLI_TIMEOUT
    from orf.mcp.config import MCPConfig

    input_md = tmp_path / "input.md"
    input_md.write_text("# heading\n\nbody\n", encoding="utf-8")

    real_run = subprocess.run

    def _slow_run(cmd, **kwargs):  # mirrors subprocess.run
        # Ignore the real CLI and hang instead; keep the dispatcher's
        # timeout/capture kwargs so TimeoutExpired is raised exactly as in
        # production.
        return real_run([sys.executable, "-c", "import time; time.sleep(20)"], **kwargs)

    # Save/restore the module-level singletons: server.py binds
    # ``_path_validator`` at import, so leaving a newly built validator (or
    # None) behind desynchronises later tests that patch that bound object.
    saved_config = common._config
    saved_validator = common._path_validator
    common.reset_config_and_validator()
    monkeypatch.setattr(
        common,
        "get_config",
        lambda: MCPConfig(allowed_directories=[tmp_path], timeout_seconds=1),
    )
    monkeypatch.setattr(common.subprocess, "run", _slow_run)

    try:
        async with _connected_session(srv.server) as session:
            started = time.monotonic()
            timed_out = await session.call_tool("info", {"file_path": str(input_md)})
            elapsed = time.monotonic() - started

            # The configured bound was enforced (not a hang).
            assert elapsed < 10, f"CLI timeout was not enforced (took {elapsed:.1f}s)"

            # Structured error contract is preserved: the timeout is a normal
            # result carrying CLI_TIMEOUT, not a dead connection.
            payload = json.loads(_text(timed_out))
            assert payload["success"] is False
            assert payload["errors"][0]["code"] == CLI_TIMEOUT
            assert CLI_TIMEOUT.endswith("_TIMEOUT")

            # #101 judgement: the next cell on the SAME session must succeed.
            ok = await session.call_tool("ping", {})
            assert ok.is_error is False, _text(ok)
            assert json.loads(_text(ok))["success"] is True
    finally:
        common._config = saved_config
        common._path_validator = saved_validator
