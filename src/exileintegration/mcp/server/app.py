"""Gateway MCP do ExileIntegration: somente leitura, local, por stdio ou Streamable HTTP em loopback."""
import argparse
import os
from contextlib import asynccontextmanager

import anyio
import uvicorn
from mcp.server.fastmcp import FastMCP

from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.integrations.poe2_mcp.backend import backend
from exileintegration.mcp.tools import catalog, character, progress, status
from exileintegration.mcp.transports.http import LocalGuard

mcp = FastMCP("ExileIntegration", host="127.0.0.1", port=8765,
              streamable_http_path="/mcp", json_response=True,
              instructions="Somente leitura. O catálogo não comprova o estado do personagem nem o patch atual. "
                           "O contexto do personagem vem do log local do jogo e os itens, de importações feitas pelo usuário; "
                           "respeite o campo origin de cada dado.")

# A ordem do registro é a ordem de tools/list; mantida igual à da POC.
status.register(mcp, backend)
catalog.register_skill(mcp, backend)
character.register(mcp)
progress.register(mcp)
catalog.register(mcp, backend)


async def serve_stdio():
    game_log.monitor.start()
    try:
        await mcp.run_stdio_async()
    finally:
        game_log.monitor.stop()
        await backend.close()


def http_app():
    """HTTP app whose log monitor and backend live with the process, not with each client session."""
    app = mcp.streamable_http_app()
    sdk_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(scope):
        game_log.monitor.start()
        try:
            async with sdk_lifespan(scope) as state:
                yield state
        finally:
            game_log.monitor.stop()
            await backend.close()

    app.router.lifespan_context = lifespan
    return app


def main():
    parser = argparse.ArgumentParser(description="Gateway MCP ExileIntegration")
    parser.add_argument("--transport", choices=("stdio", "streamable-http"),
                        default="stdio")
    parser.add_argument("--port", type=int, default=8765,
                        help="porta de loopback somente para Streamable HTTP")
    args = parser.parse_args()
    if args.transport == "stdio":
        if args.port != 8765:
            parser.error("--port aplica-se somente a Streamable HTTP")
        # The SDK owns stdout in this mode; diagnostics belong on stderr.
        anyio.run(serve_stdio)
        return
    token = os.environ.get("EXILE_GATEWAY_TOKEN", "")
    if len(token) < 32:
        raise SystemExit("Configure EXILE_GATEWAY_TOKEN com pelo menos 32 caracteres aleatorios")
    uvicorn.run(LocalGuard(http_app(), token), host="127.0.0.1", port=args.port,
                log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
