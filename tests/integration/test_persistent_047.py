"""Etapa 04.7: ciclo de vida da sessão POE2-MCP persistente, com processos reais.

Só encerra processos descendentes do gateway iniciado pelo próprio teste.
"""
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
import time

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

ROOT = support.ROOT
LOGS = Path(os.environ["LOCALAPPDATA"]) / "ExileIntegration" / "logs"


def processes():
    """pid -> (ppid, linha de comando) de todos os processos Python."""
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; ConvertTo-Json -Compress @(Get-CimInstance Win32_Process "
         "-Filter \"Name like 'python%'\" | Select-Object ProcessId,ParentProcessId,CommandLine)"],
        capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout.decode("utf-8")
    return {p["ProcessId"]: (p["ParentProcessId"], p["CommandLine"] or "") for p in json.loads(out or "[]")}


async def family(root):
    """Descendentes Python de root, inclusive ele; separa os do POE2-MCP."""
    table = await asyncio.to_thread(processes)
    found = {root} & table.keys()
    while True:
        more = {pid for pid, (parent, _) in table.items() if parent in found} - found
        if not more:
            break
        found |= more
    return found, {pid for pid in found if "src.mcp_server" in table[pid][1]}


async def survivors(pids, wait=5):
    deadline = time.monotonic() + wait
    while True:
        left = pids & (await asyncio.to_thread(processes)).keys()
        if not left or time.monotonic() > deadline:
            return left


def kill(pids):
    for pid in pids:
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


async def skill(session, name="Essence Drain"):
    begun = time.monotonic()
    response = await asyncio.wait_for(session.call_tool("get_skill_details", {"skill": name}), 150)
    value = {"status": "isError"} if response.isError else json.loads(response.content[0].text)
    return value["status"], round(time.monotonic() - begun, 3)


async def active(session):
    response = await session.call_tool("get_integration_status", {})
    return json.loads(response.content[0].text)["poe2_mcp_session_active"]


class Gateway:
    """Cliente STDIO que conhece o PID do gateway que iniciou."""

    def __init__(self, changes=""):
        self.pid_file = ROOT / "evidence" / f"pid-{secrets.token_hex(6)}.tmp"
        code = (support.PRELUDE + "\nimport os,pathlib;pathlib.Path(sys.argv[1]).write_text(str(os.getpid()))\n"
                + changes + "\n" + support.START)
        self.params = StdioServerParameters(
            command=sys.executable, args=["-c", code, str(self.pid_file)], cwd=str(ROOT))

    async def __aenter__(self):
        self.transport = stdio_client(self.params, errlog=subprocess.DEVNULL)
        read, write = await self.transport.__aenter__()
        self.session = ClientSession(read, write)
        await self.session.__aenter__()
        await self.session.initialize()
        self.pid = int(self.pid_file.read_text())
        self.pid_file.unlink()
        return self

    async def __aexit__(self, *exc):
        await self.session.__aexit__(None, None, None)
        await self.transport.__aexit__(None, None, None)


async def test_lifecycle():
    """Sob demanda, reutilização, concorrência, queda ociosa, queda em uso, encerramento."""
    out = {}
    async with Gateway() as gw:
        s = gw.session
        _, children = await family(gw.pid)
        assert not children and not await active(s), "POE2-MCP iniciado antes da primeira consulta"
        # Seis consultas simultâneas a frio precisam compartilhar uma única inicialização.
        cold = await asyncio.gather(*[skill(s, n) for n in ("Essence Drain", "Contagion", "Despair") * 2])
        assert all(status == "ok" for status, _ in cold), cold
        _, first = await family(gw.pid)
        assert await active(s)
        out["cold_concurrent_seconds"] = [t for _, t in cold]
        for _ in range(10):
            status, seconds = await skill(s)
            assert status == "ok" and seconds < 5, (status, seconds)
        _, same = await family(gw.pid)
        assert same == first, "o processo interno mudou entre consultas"
        out["internal_processes"] = len(first)

        kill(first)  # queda com a sessão ociosa
        await asyncio.sleep(1)
        assert not await active(s), "status informou sessão ativa após a queda"
        status, seconds = await skill(s)
        assert status == "ok", status
        _, second = await family(gw.pid)
        assert second and not second & first
        out["idle_crash_recovery_seconds"] = seconds
        everyone, _ = await family(gw.pid)
        begun = time.monotonic()
    out["client_close_seconds"] = round(time.monotonic() - begun, 3)
    assert not await survivors(everyone), "processos remanescentes após encerramento normal"
    return out


# Encerra o filho assim que a primeira consulta sai; as seguintes passam normalmente.
CRASH_IN_FLIGHT = """
import asyncio
sdk = sys.modules['mcp.client.stdio']
create = sdk._create_platform_compatible_process
procs = []
async def spy(*a, **k):
    procs.append(await create(*a, **k)); return procs[-1]
sdk._create_platform_compatible_process = spy
call = m.ClientSession.call_tool
async def crash(self, *a, **k):
    if len(procs) == 1:
        import win32job; win32job.TerminateJobObject(procs[0]._job_object, 1)
    return await call(self, *a, **k)
m.ClientSession.call_tool = crash
"""

# A primeira consulta nunca responde.
HANG_ONCE = """
import asyncio
m.CALL_TIMEOUT = 3
call = m.ClientSession.call_tool
hung = []
async def hang(self, *a, **k):
    if not hung:
        hung.append(1); await asyncio.sleep(3600)
    return await call(self, *a, **k)
m.ClientSession.call_tool = hang
"""


async def test_crash_in_flight():
    async with Gateway(CRASH_IN_FLIGHT) as gw:
        status, seconds = await skill(gw.session)
        assert status == "ok", status
        everyone, _ = await family(gw.pid)
    assert not await survivors(everyone)
    return {"seconds_including_two_starts": seconds}


async def test_hang():
    async with Gateway(HANG_ONCE) as gw:
        status, seconds = await skill(gw.session)
        assert status == "unavailable", status
        assert not await active(gw.session)
        _, children = await family(gw.pid)
        assert not children, "filho travado não foi encerrado"
        again, recovery = await skill(gw.session)
        assert again == "ok", again
        everyone, _ = await family(gw.pid)
    assert not await survivors(everyone)
    return {"timeout_seconds": seconds, "recovery_seconds": recovery}


async def test_cancelled_caller():
    """Um pedido cancelado durante a partida não derruba nem duplica a sessão."""
    async with Gateway() as gw:
        task = asyncio.create_task(skill(gw.session))
        await asyncio.sleep(4)
        _, starting = await family(gw.pid)
        # O SDK não envia cancelamento sozinho; a notificação usa o id do pedido em curso.
        from mcp.types import CancelledNotification, CancelledNotificationParams, ClientNotification
        request_id = gw.session._request_id - 1
        await gw.session.send_notification(ClientNotification(CancelledNotification(
            params=CancelledNotificationParams(requestId=request_id))))
        cancelled, _ = await asyncio.gather(task, return_exceptions=True), None
        status, seconds = await skill(gw.session)
        assert status == "ok", status
        _, children = await family(gw.pid)
        assert starting and children == starting, (starting, children)
        everyone, _ = await family(gw.pid)
    assert not await survivors(everyone)
    return {"cancelled_result": type(cancelled[0]).__name__, "next_seconds": seconds}


async def test_close_while_starting():
    async with Gateway() as gw:
        task = asyncio.create_task(skill(gw.session))
        await asyncio.sleep(4)
        everyone, children = await family(gw.pid)
        assert children
    await asyncio.gather(task, return_exceptions=True)
    assert not await survivors(everyone), "processos remanescentes após fechar durante a partida"
    return {"processes_seen": len(everyone)}


def start_http():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    token = secrets.token_urlsafe(40)
    proc = subprocess.Popen([sys.executable, *support.HTTP, "--port", str(port)],
                            env={**os.environ, "EXILE_GATEWAY_TOKEN": token}, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    return proc, f"http://127.0.0.1:{port}/mcp", token


async def http_query(url, token):
    async with httpx.AsyncClient(headers={"Authorization": "Bearer " + token}, timeout=150, trust_env=False) as client:
        async with streamable_http_client(url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await skill(session)


async def test_http(graceful):
    """A sessão interna sobrevive à saída de clientes HTTP e termina com o servidor."""
    proc, url, token = start_http()
    try:
        async with httpx.AsyncClient(trust_env=False) as http:
            for _ in range(60):
                try:
                    if (await http.post(url, json={}, timeout=1)).status_code == 401:
                        break
                except httpx.TransportError:
                    await asyncio.sleep(0.5)
        one = await http_query(url, token)
        everyone, first = await family(proc.pid)
        two = await http_query(url, token)
        _, second = await family(proc.pid)
        assert one[0] == two[0] == "ok", (one, two)
        assert first and first == second, "novo cliente HTTP não reutilizou a sessão"
        assert two[1] < 5, two
        begun = time.monotonic()
        if graceful:
            import signal
            proc.send_signal(signal.CTRL_BREAK_EVENT)
        else:
            proc.kill()  # queda abrupta: o Job Object do Windows encerra os filhos
        code = await asyncio.to_thread(proc.wait, 30)
        seconds = round(time.monotonic() - begun, 3)
        assert not await survivors(everyone), "processos remanescentes após parar o HTTP"
        return {"first_client_seconds": one[1], "second_client_seconds": two[1],
                "exit_code": code, "stop_seconds": seconds}
    finally:
        if proc.poll() is None:
            proc.kill()


async def test_log_recovery():
    """Log bruto deixado pela queda abrupta anterior é sanitizado na partida seguinte."""
    raw = LOGS / f"child-0-{secrets.token_hex(12)}.raw"
    raw.write_bytes(b"password=example-secret\n")
    async with Gateway() as gw:
        assert (await skill(gw.session))[0] == "ok"
        live = list(LOGS.glob(f"child-{gw.pid}-*.raw"))
        assert len(live) == 1, live
    assert not raw.exists() and not live[0].exists()
    assert live[0].with_suffix(".log").is_file()
    recovered = raw.with_suffix(".log")
    assert b"example-secret" not in recovered.read_bytes()
    recovered.unlink()
    return {"raw_left": len(list(LOGS.glob(f"child-{gw.pid}-*.raw")))}


async def main():
    tests = {"lifecycle": test_lifecycle, "crash_in_flight": test_crash_in_flight, "hang": test_hang,
             "cancelled_caller": test_cancelled_caller, "close_while_starting": test_close_while_starting,
             "http_graceful": lambda: test_http(True), "http_killed": lambda: test_http(False),
             "log_recovery": test_log_recovery}
    chosen = sys.argv[1:] or list(tests)
    results = {}
    for name in chosen:
        try:
            results[name] = {"pass": True, **await tests[name]()}
        except Exception as exc:
            results[name] = {"pass": False, "error": repr(exc)[:600]}
        print(name, json.dumps(results[name], ensure_ascii=False), flush=True)
    if len(chosen) == len(tests):
        (ROOT / "evidence" / "persistent-047.json").write_text(
            json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(not all(r["pass"] for r in results.values()))


if __name__ == "__main__":
    asyncio.run(main())
