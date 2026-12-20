"""Sessão persistente com a cópia isolada do POE2-MCP, limitada a ferramentas internas de leitura."""
import asyncio
import os
import re
import sys
from contextlib import AsyncExitStack, suppress

import anyio
from mcp import ClientSession, McpError, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import CONNECTION_CLOSED

from exileintegration.catalog import details as catalog
from exileintegration.configuration import paths
from exileintegration.diagnostics.child_logs import child_stderr_log, clean

RUNTIME = paths.POE2_RUNTIME
VERSION = paths.POE2_VERSION
ALLOWED_INTERNAL = frozenset({"inspect_spell_gem", catalog.INTERNAL})
START_TIMEOUT = 90
CALL_TIMEOUT = 15
# A persistent child keeps its log open; past this size the session is recycled.
CHILD_LOG_ACTIVE_LIMIT = 16 * 1024 * 1024


class BackendLost(RuntimeError):
    """The internal session ended before answering."""


class Backend:
    """One POE2-MCP session, started on demand and shared by every query.

    The SDK's context managers must be entered and exited by the same task, so
    a dedicated owner task holds them while callers come and go.
    """

    def __init__(self):
        self.session = None
        self.lock = asyncio.Lock()
        self._read = None
        self._log = None
        self._owner = None
        self._ready = None
        self._stop = None

    @property
    def active(self) -> bool:
        # The SDK closes the sending side of this stream when the child's stdout ends.
        return (self.session is not None and not self._owner.done()
                and self._read.statistics().open_send_streams > 0)

    async def _open(self, stack: AsyncExitStack):
        env = {k: v for k, v in os.environ.items()
               if not re.search(r"(?:TOKEN|SECRET|PASSWORD|API[_-]?KEY|POESESSID|CREDENTIAL)",
                                k, re.IGNORECASE)}
        env.update({"POE2_MCP_NO_CODE_CHECK": "1", "POE2_MCP_NO_DATA_FETCH": "1",
               "POE2_MCP_AUTO_UPDATE": "0", "REDIS_ENABLED": "false",
               "ENABLE_AI_INSIGHTS": "false", "ENABLE_TRADE_INTEGRATION": "false"})
        params = StdioServerParameters(command=sys.executable, args=["-m", "src.mcp_server"], cwd=str(RUNTIME), env=env)
        log = stack.enter_context(child_stderr_log())
        read, write = await stack.enter_async_context(stdio_client(params, errlog=log))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        listed = await session.list_tools()
        if not ALLOWED_INTERNAL.issubset({tool.name for tool in listed.tools}):
            raise RuntimeError("ferramenta interna permitida ausente")
        return session, read, log

    async def _own(self, ready: asyncio.Future, stop: asyncio.Event):
        stack = AsyncExitStack()
        try:
            async with asyncio.timeout(START_TIMEOUT):
                self.session, self._read, self._log = await self._open(stack)
            ready.set_result(None)
            await stop.wait()
        except BaseException as exc:
            if not ready.done():
                ready.set_exception(BackendLost("inicialização interrompida")
                                    if isinstance(exc, asyncio.CancelledError) else exc)
                ready.exception()  # The caller may be gone; avoid an "unretrieved" warning.
        finally:
            self.session = self._read = self._log = None
            # A dead child may make the SDK's cleanup raise; there is nothing left to save.
            with suppress(Exception, asyncio.CancelledError):
                await stack.aclose()

    async def connect(self):
        """Ensure a usable session. Callers must hold the lock."""
        if self._owner and self._ready.done() and not (
                self.active and os.fstat(self._log.fileno()).st_size <= CHILD_LOG_ACTIVE_LIMIT):
            await self.close()
        if self._owner is None:
            if not RUNTIME.is_dir() or not VERSION.is_file():
                raise RuntimeError("POE2-MCP isolado indisponível")
            self._ready = asyncio.get_running_loop().create_future()
            self._stop = asyncio.Event()
            self._owner = asyncio.create_task(self._own(self._ready, self._stop))
        # A cancelled caller does not waste the startup: the next one waits for it.
        await asyncio.shield(self._ready)

    async def _request(self, name: str, arguments: dict):
        owner = self._owner
        if not self.active:
            raise BackendLost("sessão interna encerrada")
        request = asyncio.create_task(self.session.call_tool(name, arguments))
        try:
            await asyncio.wait({request, owner}, timeout=CALL_TIMEOUT, return_when=asyncio.FIRST_COMPLETED)
            if request.done():
                return request.result()
            if owner.done():
                raise BackendLost("sessão interna encerrada")
            raise TimeoutError("consulta interna excedeu o tempo limite")
        except McpError as exc:
            if exc.error.code == CONNECTION_CLOSED:
                raise BackendLost("sessão interna encerrada") from exc
            raise
        except (anyio.ClosedResourceError, anyio.BrokenResourceError) as exc:
            raise BackendLost("sessão interna encerrada") from exc
        finally:
            request.cancel()

    async def call(self, name: str, arguments: dict):
        if name not in ALLOWED_INTERNAL:
            raise ValueError("ferramenta interna não autorizada")
        async with self.lock:
            try:
                await self.connect()
                try:
                    result = await self._request(name, arguments)
                except BackendLost:
                    # Internal tools are read-only, so one repeat on a new session is safe.
                    await self.close()
                    await self.connect()
                    result = await self._request(name, arguments)
            except (TimeoutError, BackendLost):
                await self.close()  # The child may be hung; the next query starts clean.
                raise
        if result.isError:
            raise ValueError("consulta interna retornou erro")
        return clean("\n".join(item.text for item in result.content if item.type == "text"))

    async def close(self):
        owner = self._owner
        if owner is None:
            return
        self._stop.set()
        if not self._ready.done():
            owner.cancel()
        with anyio.CancelScope(shield=True):
            await asyncio.wait({owner})
        if self._owner is owner:
            self._owner = None


backend = Backend()
