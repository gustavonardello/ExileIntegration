"""Live STDIO regression for the 04.5.5 child-stderr change."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from test_stdio import EXPECTED

PARAMS = StdioServerParameters(command=sys.executable, args=support.STDIO, cwd=str(support.ROOT))


async def call(session, name, args):
    begun = time.monotonic()
    response = await asyncio.wait_for(session.call_tool(name, args), 120)
    value = json.loads(response.content[0].text)
    return {"tool": name, "skill": args.get("skill"), "seconds": round(time.monotonic() - begun, 3),
            "is_error": bool(response.isError), "status": value.get("status"),
            "error": value.get("error"), "revision": value.get("revision")}


async def main():
    async with stdio_client(PARAMS) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            listed = await session.list_tools()
            names = sorted(tool.name for tool in listed.tools)
            assert names == EXPECTED
            first = await call(session, "get_integration_status", {})
            assert first["status"] == "running"
            sequential = []
            for i in range(20):
                item = await call(session, "get_skill_details", {"skill": "Essence Drain" if i % 2 == 0 else "Contagion"})
                assert item["status"] == "ok" and not item["is_error"], item
                sequential.append(item)
            concurrent = await asyncio.gather(*[
                call(session, "get_skill_details", {"skill": skill})
                for skill in ("Essence Drain", "Contagion", "Essence Drain", "Contagion")])
            assert all(x["status"] == "ok" and not x["is_error"] for x in concurrent), concurrent
            missing = await call(session, "get_skill_details", {"skill": "No Such Skill"})
            assert missing["status"] == "not_found"
            last = await call(session, "get_integration_status", {})
            assert last["status"] == "running"
    print(json.dumps({"protocol": init.protocolVersion, "tools": names, "first": first,
                      "sequential": sequential, "concurrent": concurrent,
                      "missing": missing, "last": last}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
