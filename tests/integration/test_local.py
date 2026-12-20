"""Live loopback smoke test; writes only a sanitized summary."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json
import os
import secrets
import socket
import subprocess

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from test_stdio import EXPECTED



async def main():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}/mcp"
    token = secrets.token_urlsafe(40)
    env = {**os.environ, "EXILE_GATEWAY_TOKEN": token}
    proc = subprocess.Popen([sys.executable, *support.HTTP, "--port", str(port)], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    summary = {"transport": "streamable-http", "endpoint": "loopback", "tests": {}}
    try:
        async with httpx.AsyncClient(trust_env=False) as http:
            for _ in range(60):
                try:
                    r = await http.post(url, json={}, timeout=1)
                    if r.status_code == 401:
                        break
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    pass
                await asyncio.sleep(0.5)
            summary["tests"]["unauthenticated_rejected"] = r.status_code == 401
        async with httpx.AsyncClient(headers={"Authorization": "Bearer " + token}, timeout=120, trust_env=False) as client:
          async with streamable_http_client(url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                init = await session.initialize()
                summary["protocol"] = init.protocolVersion
                listed = await session.list_tools()
                names = sorted(tool.name for tool in listed.tools)
                summary["tools"] = names
                summary["tests"]["allowlist"] = names == EXPECTED
                for name, args in [("get_integration_status", {}), ("get_game_data_version", {}), ("get_recent_game_events", {"limit": 101}),
                                   *[("get_skill_details", {"skill": x}) for x in
                                     ("Essence Drain", "Contagion", "Dark Effigy", "Despair", "No Such Skill")],
                                   ("get_skill_details", {"skill": "../bad"})]:
                    result = await session.call_tool(name, args)
                    content = "\n".join(c.text for c in result.content if c.type == "text")
                    key = name + (":" + args["skill"] if "skill" in args else "")
                    summary["tests"][key] = {"is_error": bool(result.isError), "length": len(content),
                                             "sample": content[:350]}
                try:
                    blocked = await session.call_tool("clear_cache", {})
                    summary["tests"]["unlisted_call_rejected"] = bool(blocked.isError)
                except Exception:
                    summary["tests"]["unlisted_call_rejected"] = True
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        summary["tests"]["process_terminated"] = proc.poll() is not None
        (support.ROOT / "evidence" / "local-http.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
