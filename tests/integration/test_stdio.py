"""Exercise the gateway as a real local MCP stdio subprocess."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json
import subprocess

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = support.ROOT
SERVER = support.SERVER
variant = support.variant
EXPECTED = ["get_ascendancy_details", "get_build_progress", "get_campaign_progress", "get_character_context",
            "get_character_items",
            "get_game_data_version", "get_integration_status", "get_item_details", "get_passive_details",
            "get_recent_game_events", "get_skill_details", "get_support_details"]


async def exercise(args, names):
    params = StdioServerParameters(command=sys.executable, args=args, cwd=str(HERE))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            init = await asyncio.wait_for(session.initialize(), 20)
            listed = await asyncio.wait_for(session.list_tools(), 20)
            assert sorted(t.name for t in listed.tools) == EXPECTED
            results = {}
            for name, arguments in names:
                response = await asyncio.wait_for(session.call_tool(name, arguments), 120)
                assert not response.isError, (name, response)
                value = json.loads(response.content[0].text)
                results[name + (":" + arguments["skill"] if arguments else "")] = value
            return init, results


def verify_raw_stdout():
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params":
         {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "raw-check", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    ]
    proc = subprocess.Popen([sys.executable, *support.STDIO],
                            cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    proc.stdin.write((json.dumps(messages[0]) + "\n").encode())
    proc.stdin.flush()
    first = proc.stdout.readline()
    proc.stdin.write((json.dumps(messages[1]) + "\n" + json.dumps(messages[2]) + "\n").encode())
    proc.stdin.flush()
    second = proc.stdout.readline()
    proc.stdin.close()
    proc.stdin = None
    rest, stderr = proc.communicate(timeout=30)
    stdout = first + second + rest
    assert proc.returncode == 0, stderr.decode(errors="replace")[-1000:]
    lines = [json.loads(line) for line in stdout.splitlines()]
    assert {line.get("id") for line in lines} >= {1, 2}
    assert all(line.get("jsonrpc") == "2.0" for line in lines), lines
    return {"json_rpc_lines": len(lines), "exit_code": proc.returncode,
            "stderr_bytes": len(stderr)}


async def main():
    if "--timeout-only" in sys.argv:
        _, timed = await exercise(variant("m.CALL_TIMEOUT=0.1"),
            [("get_skill_details", {"skill": "Essence Drain"}),
             ("get_integration_status", {})])
        print(json.dumps(timed, ensure_ascii=False))
        return
    args = support.STDIO
    queries = [("get_integration_status", {}), ("get_game_data_version", {})]
    queries += [("get_skill_details", {"skill": skill}) for skill in
                ("Essence Drain", "Contagion", "Dark Effigy", "Despair", "No Such Skill")]
    init, results = await exercise(args, queries)
    assert results["get_integration_status"]["status"] == "running"
    assert results["get_game_data_version"].get("revision")
    for skill in ("Essence Drain", "Contagion", "Dark Effigy", "Despair"):
        assert results["get_skill_details:" + skill]["status"] == "ok"
    assert results["get_skill_details:No Such Skill"]["status"] == "not_found"

    _, unavailable = await exercise(variant("m.RUNTIME=ROOT/'absent-runtime'"),
        [("get_skill_details", {"skill": "Essence Drain"}), ("get_integration_status", {})])
    assert unavailable["get_skill_details:Essence Drain"]["status"] == "unavailable"
    assert unavailable["get_integration_status"]["status"] == "running"

    _, timed = await exercise(variant("m.CALL_TIMEOUT=0.1"),
        [("get_skill_details", {"skill": "Essence Drain"}),
         ("get_skill_details", {"skill": "Contagion"}), ("get_integration_status", {})])
    assert timed["get_skill_details:Essence Drain"]["status"] == "unavailable"
    assert timed["get_skill_details:Contagion"]["status"] == "unavailable"
    assert timed["get_integration_status"]["status"] == "running"

    print(json.dumps({"protocol": init.protocolVersion,
        "capabilities": init.capabilities.model_dump(exclude_none=True),
        "tools": EXPECTED,
        "results": {key: {k: v for k, v in value.items() if k != "details"}
                    for key, value in results.items()},
        "unavailable": unavailable, "timeout": timed,
        "stdout": verify_raw_stdout() if "--skip-raw" not in sys.argv else "verified separately"},
        ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
