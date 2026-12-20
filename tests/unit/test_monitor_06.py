"""Etapa 06: acompanhamento incremental do Client.txt, com logs sintéticos e via MCP STDIO.

Com --real, repete uma cópia em memória do log desta máquina em pedaços e mede o custo,
sem gravar seu conteúdo.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json
import os
import random
import tempfile
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from exileintegration.integrations.game_logs import client_log as game_log
from test_game_log_05 import BASE, NEW, HERE, Log, area, level, line, login, opening


def raw(*lines):
    return ("\r\n".join(lines) + "\r\n").encode()


def append(path, data):
    with path.open("ab") as out:
        out.write(data)


def levels():
    return [e["level"] for e in game_log.Snapshot().events if e["type"] == "level"]


class Reads:
    """Conta os bytes entregues ao parser."""

    def __enter__(self):
        self.bytes, self.original = 0, game_log.LogMonitor._consume

        def counted(monitor, text):
            self.bytes += len(text.encode())
            self.original(monitor, text)
        game_log.LogMonitor._consume = counted
        return self

    def __exit__(self, *exc):
        game_log.LogMonitor._consume = self.original


def test_only_new_bytes():
    filler = [line("10:00:00", f"ruído {n}") for n in range(5000)]
    with Log(level("10:00:00", "Alfa", 9), *filler) as path:
        assert levels() == [9]
        new = raw(level("10:01:00", "Alfa", 10))
        with Reads() as reads:
            assert levels() == [9] and reads.bytes == 0, "reprocessou sem mudança"
            append(path, new)
            assert levels() == [9, 10] and reads.bytes == len(new), reads.bytes


def test_any_split():
    """Cortes em qualquer byte, inclusive dentro de um caractere, dão o mesmo resultado."""
    data = raw(opening(), login(), *area("10:01:00", "G1_7", 7, "O Cemitério dos Eternos"),
               level("10:02:00", "Alfa", 9), line("10:03:00", ": Alfa (魔女)は現在レベル10です"),
               *area("10:04:00", "G1_town", 15, "Acampamento Clearfell"), line("10:05:00", ": Alfa morreu."))
    with Log(raw=data):
        whole = game_log.Snapshot().events
    assert len(whole) == 7 and whole[2]["area_name"] == "O Cemitério dos Eternos"
    for cut in range(len(data) + 1):
        with Log(raw=data[:cut]) as path:
            game_log.Snapshot()
            append(path, data[cut:])
            assert game_log.Snapshot().events == whole, cut
    with Log(raw=b"\xef\xbb\xbf" + data):
        assert game_log.Snapshot().events == whole, "BOM"


def test_truncated():
    """Esvaziado no lugar: menor que antes, ou já maior que a posição anterior."""
    old = [level("10:00:00", "Alfa", 9), level("10:01:00", "Alfa", 10)]
    for extra in (0, 200):
        with Log(*old) as path:
            assert levels() == [9, 10]
            new = [level("11:00:00", "Alfa", 11)] + [line("11:00:01", "ruído")] * extra
            path.write_bytes(raw(*new))
            assert (path.stat().st_size > len(raw(*old))) == bool(extra)
            assert levels() == [9, 10, 11], extra
    with Log(*old) as path:
        levels()
        path.write_bytes(b"")
        assert levels() == [9, 10]
        append(path, raw(level("11:00:00", "Alfa", 11)))
        assert levels() == [9, 10, 11]


def test_rotated():
    with Log(level("10:00:00", "Alfa", 9)) as path:
        assert levels() == [9]
        path.rename(path.with_suffix(".old"))  # O monitor não segura o arquivo.
        assert game_log_status() == "unavailable"
        path.write_bytes(raw(level("11:00:00", "Alfa", 10)))
        assert levels() == [9, 10]
    # Cópia aparada: as linhas repetidas não são contadas duas vezes.
    lines = [line(f"10:0{n}:00", ": Alfa morreu.") for n in range(6)]
    with Log(level("09:00:00", "Alfa", 9), *lines) as path:
        assert game_log.character_context()["deaths_in_window"]["value"] == 6
        copy = path.with_suffix(".new")
        copy.write_bytes(raw(*lines[3:]))
        os.replace(copy, path)
        got = game_log.character_context()
        assert got["deaths_in_window"]["value"] == 6 and got["character"]["level"]["value"] == 9


def game_log_status():
    try:
        game_log.Snapshot()
    except game_log.LogUnavailable:
        return "unavailable"
    return "ok"


def test_other_install():
    """Outro arquivo é outro histórico; nada do anterior é misturado."""
    with Log(level("10:00:00", "Alfa", 9)):
        assert levels() == [9]
    with Log(level("09:00:00", "Beta", 30)):
        assert levels() == [30]


def test_limits():
    keep = game_log.MAX_EVENTS, game_log.WINDOW_BYTES
    try:
        game_log.MAX_EVENTS = 5
        with Log(*[level(f"10:00:{n:02}", "Alfa", n) for n in range(1, 11)]) as path:
            snap = game_log.Snapshot()
            assert len(snap.events) == 5 and snap.truncated and snap.first_at.endswith("10:00:06")
            append(path, raw(level("10:01:00", "Alfa", 11)))
            assert levels() == [7, 8, 9, 10, 11]
        game_log.WINDOW_BYTES = 300
        with Log(*[level("10:00:00", "Alfa", n) for n in range(1, 21)]) as path:
            first = levels()
            append(path, raw(level("10:01:00", "Alfa", 21)))
            assert levels() == (first + [21])[-5:]
    finally:
        game_log.MAX_EVENTS, game_log.WINDOW_BYTES = keep


def test_background():
    """Sem consultas, o monitor lê sozinho, espera o arquivo existir e para quando pedido."""
    keep, game_log.POLL_SECONDS = game_log.POLL_SECONDS, 0.05
    watch = game_log.LogMonitor()
    try:
        with Log(level("10:00:00", "Alfa", 9)) as path:
            data = path.read_bytes()
            path.unlink()
            watch.start()
            time.sleep(0.3)
            assert watch.events == []
            path.write_bytes(data)
            time.sleep(0.5)
            assert [e["level"] for e in watch.events] == [9]
            for _ in range(200):  # O jogo pode renomear e apagar enquanto o monitor lê.
                try:
                    path.rename(path.with_suffix(".x"))
                    path.with_suffix(".x").rename(path)
                except PermissionError:
                    time.sleep(0.01)
            watch.stop()
            time.sleep(0.3)
            append(path, raw(level("10:01:00", "Alfa", 10)))
            time.sleep(0.3)
            assert len(watch.events) == 1, "continuou após stop()"
    finally:
        watch.stop()
        game_log.POLL_SECONDS = keep


async def test_gateway():
    """Gateway real: evento escrito e apagado do arquivo entre consultas continua conhecido."""
    with Log(level("10:00:00", "Alfa", 9)) as path:
        params = StdioServerParameters(command=sys.executable, args=support.STDIO,
                                       cwd=str(HERE), env=dict(os.environ))

        async def ask(session, tool):
            return json.loads((await session.call_tool(tool, {})).content[0].text)
        with open(os.devnull, "w") as quiet:
            async with stdio_client(params, errlog=quiet) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    assert {t.name for t in (await session.list_tools()).tools} == BASE | NEW
                    await asyncio.sleep(1)
                    append(path, raw(line("10:01:00", ": Alfa morreu.")))
                    await asyncio.sleep(2 * game_log.POLL_SECONDS + 1)
                    path.write_bytes(raw(*area("10:02:00", "G1_2", 2, "Clearfell")))
                    got = await ask(session, "get_character_context")  # Primeira consulta da sessão.
                    assert got["character"]["level"]["value"] == 9 and got["deaths_in_window"]["value"] == 1
                    assert got["current_area"]["value"]["name"] == "Clearfell"
                    append(path, raw(level("10:03:00", "Alfa", 10), line("10:03:01", "#Fulano: segredo"),
                                     level("10:03:02", "Estranho", 40)))
                    got, events = await ask(session, "get_character_context"), await ask(session, "get_recent_game_events")
                    assert got["character"]["level"]["value"] == 10
                    text = json.dumps([got, events])
                    assert not any(word in text for word in ("Fulano", "segredo", "Estranho", path.parent.name))


def check_real():
    source = game_log.find_log()
    before = source.stat()
    data = source.read_bytes()
    data = data[:data.rfind(b"\n") + 1]
    with Log(raw=data):
        started = time.perf_counter()
        whole = game_log.Snapshot().events
        first = time.perf_counter() - started
    rng, position = random.Random(6), 0
    with Log(raw=b"") as path:
        while position < len(data):
            size = rng.randint(1, 20_000)
            append(path, data[position:position + size])
            position += size
            game_log.Snapshot()
        assert game_log.Snapshot().events == whole, "leitura em pedaços divergiu"
    watch = game_log.LogMonitor()
    watch.poll()
    cpu, started = time.process_time(), time.perf_counter()
    for _ in range(2000):
        watch.poll(rediscover=False)
    cpu, wall = (time.process_time() - cpu) / 2000, (time.perf_counter() - started) / 2000
    after = source.stat()
    print(f"real: {len(data)} bytes, {len(whole)} eventos, em pedaços = inteiro | primeira leitura {first * 1000:.1f} ms"
          f" | ciclo sem novidade {wall * 1000:.3f} ms, CPU {cpu * 1000:.3f} ms"
          f" ({cpu / game_log.POLL_SECONDS * 100:.4f}% de um núcleo)"
          f" | log inalterado: {(before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)}")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            result = test()
            if asyncio.iscoroutine(result):
                asyncio.run(result)
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        check_real()
