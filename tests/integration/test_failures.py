"""Focused failure-path checks without a network listener or game data."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio

from exileintegration.integrations.poe2_mcp import backend as mod

path = Path(__file__)


class SlowSession:
    async def call_tool(self, _name, _arguments):
        await asyncio.sleep(1)


class FakeRead:
    def statistics(self):
        return type("Stats", (), {"open_send_streams": 1})()


async def main():
    backend = mod.Backend()
    original = mod.RUNTIME
    mod.RUNTIME = Path(__file__).with_name("absent-runtime")
    try:
        try:
            await backend.connect()
            raise AssertionError("unavailable backend unexpectedly connected")
        except RuntimeError:
            print("unavailable_backend: pass")
    finally:
        mod.RUNTIME = original
    closed = []

    async def fake_open(stack):
        stack.callback(closed.append, True)
        return SlowSession(), FakeRead(), log

    log = path.open("rb")
    backend._open = fake_open
    original_timeout = mod.CALL_TIMEOUT
    mod.CALL_TIMEOUT = 0.01
    try:
        try:
            await backend.call("inspect_spell_gem", {"spell_name": "Essence Drain"})
            raise AssertionError("timeout was not raised")
        except TimeoutError:
            assert closed == [True] and backend.session is None and not backend.active
            print("timeout_cleanup: pass")
    finally:
        mod.CALL_TIMEOUT = original_timeout
        log.close()
    try:
        await backend.call("clear_cache", {})
        raise AssertionError("internal denylist failed")
    except ValueError:
        print("internal_allowlist: pass")


if __name__ == "__main__":
    asyncio.run(main())
