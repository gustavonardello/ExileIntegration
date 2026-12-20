"""Kill the first real POE2-MCP child during handshake, then verify recovery."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CODE = """
import asyncio, importlib, importlib.util, sys
sdk = importlib.import_module('mcp.client.stdio')
original = sdk._create_platform_compatible_process
first = True
async def create(*args, **kwargs):
    global first
    process = await original(*args, **kwargs)
    if first:
        first = False
        async def stop():
            await asyncio.sleep(0.5)
            process.kill()
        asyncio.create_task(stop())
    return process
sdk._create_platform_compatible_process = create
sys.path.insert(0, sys.argv[1])
from exileintegration.mcp.server.app import main
sys.argv = ['exileintegration', '--transport', 'stdio']
main()
"""


async def main():
    params = StdioServerParameters(command=sys.executable, args=["-c", CODE, str(support.ROOT / "src")],
                                    cwd=str(support.ROOT))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            start = time.monotonic()
            first = await asyncio.wait_for(session.call_tool("get_skill_details", {"skill": "Essence Drain"}), 120)
            first_seconds = round(time.monotonic() - start, 3)
            start = time.monotonic()
            second = await asyncio.wait_for(session.call_tool("get_skill_details", {"skill": "Contagion"}), 120)
            second_seconds = round(time.monotonic() - start, 3)
            status = await session.call_tool("get_integration_status", {})
            second_value = json.loads(second.content[0].text)
            assert first.isError
            assert not second.isError and second_value["status"] == "ok"
            assert not status.isError
    print(json.dumps({"first_is_error": bool(first.isError), "first_seconds": first_seconds,
                      "first_error": first.content[0].text.splitlines()[-1],
                      "second_seconds": second_seconds, "second": second_value["status"],
                      "status_is_error": bool(status.isError)}))


if __name__ == "__main__":
    asyncio.run(main())
