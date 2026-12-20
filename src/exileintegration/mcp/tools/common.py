"""Apoio comum às ferramentas MCP."""
import asyncio

from exileintegration.integrations.game_logs import client_log as game_log


async def read_game_log(reader, *args) -> dict:
    try:
        return await asyncio.to_thread(reader, *args)
    except game_log.LogUnavailable as exc:
        return {"status": "unavailable", "error": str(exc)}
