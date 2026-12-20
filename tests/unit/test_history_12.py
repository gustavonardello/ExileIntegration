"""Etapa 12: histórico local, com logs e bancos temporários, e via MCP STDIO.

Com --real, importa o Client.txt desta máquina para um banco temporário e compara as
respostas com e sem o log, sem ligar o histórico do projeto.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import asyncio
import json
import os
import subprocess
import tempfile
import threading
import time
from contextlib import closing
from datetime import datetime, timedelta

from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.persistence import history as history
from test_build_10 import PLAN
from exileintegration.builds.plan import FILE
from test_campaign_09 import check, go, position
from test_game_log_05 import BASE, HERE, NEW, Log, area, ask, level, line, login, opening
from test_monitor_06 import append, raw
from test_state_08 import BUILD, BuildFile

PLAYED = [opening(), login(), *go("10:01:00", "G1_2", "Mata"), level("10:02:00", "Alfa", 5),
          *go("10:03:00", "G1_4", "Bosque"), line("10:04:00", ": Alfa morreu."),
          line("10:05:00", "@Fulano: mensagem privada"), level("10:06:00", "Amigo", 40)]


class History(Log):
    """Log temporário com um histórico ao lado, ligado ou não."""

    def __init__(self, *lines, on=True, **options):
        super().__init__(*lines, **options)
        self.on = on

    def __enter__(self):
        path = super().__enter__()
        os.environ["EXILE_HISTORY"] = str(path.with_name("dados") / "history.db")
        if self.on:
            history.turn_on(history.MAX_MONTHS)
        return path

    def __exit__(self, *exc):
        os.environ.pop("EXILE_HISTORY")
        super().__exit__(*exc)


def fresh():
    """Um Gateway recém-aberto: nada na memória."""
    game_log.monitor = game_log.LogMonitor()


def campaign():
    got = json.loads(json.dumps(game_log.campaign_progress()))
    check(got)
    return got


def rows(columns="type, area_id, character, level"):
    with closing(history._connect()) as db:
        return db.execute(f"SELECT {columns} FROM events ORDER BY at, id").fetchall()


def test_off():
    """Desligado: nada é criado e a resposta não muda."""
    with History(*PLAYED, on=False) as path:
        fresh()
        got = campaign()
        assert "history" not in got and not history.history_path().parent.exists()
        os.environ["EXILE_HISTORY"] = ""
        assert history.history_path() is None, "log escolhido à mão usaria o histórico do projeto"
        os.environ["EXILE_HISTORY"] = "x"
    assert history.history_path() == history.DEFAULT


def test_what_is_stored():
    with History(*PLAYED):
        fresh()
        game_log.monitor.poll()
        assert rows() == [("game_opened", "", None, 0), ("login", "", None, 0), ("area", "g1_2", None, 0),
                          ("level", "", "Alfa", 5), ("area", "g1_4", None, 0), ("death", "", "Alfa", 0)], rows()
        data = history.history_path().read_bytes()
        assert b"Amigo" not in data and b"Fulano" not in data and b"mensagem" not in data


def test_reread():
    """Reler, reabrir e trocar o arquivo não repete eventos; o nome atrasado da área é completado."""
    with History(*PLAYED) as path:
        for _ in range(3):
            fresh()
            game_log.monitor.poll()
        assert len(rows()) == 6
        append(path, raw(*area("10:10:00", "G1_5", 6)))
        game_log.monitor.poll()
        assert rows("area_name")[-1] == (None,)
        append(path, raw(line("10:10:00", "[SCENE] Set Source [Túmulo]")))
        game_log.monitor.poll()
        assert rows("area_name")[-1] == ("Túmulo",) and len(rows()) == 7


def test_log_gone():
    with History(*PLAYED) as path:
        fresh()
        before = campaign()
        assert before["status"] == "ok" and before["history"]["value"] == 0
        path.write_bytes(raw(login("11:00:00"), *go("11:01:00", "G1_5")))
        fresh()
        got = campaign()
        assert got["character"]["name"]["value"] == "Alfa" and got["history"]["value"] == 6, got["history"]
        assert got["history"]["source"] == "local_history" and got["history"]["starts_at"].startswith("2026-12-16T10:00:00")
        assert [v["area"]["id"] for v in got["visited_areas"]["value"]] == ["g1_2", "g1_4", "g1_5"]
        # O contexto continua restrito ao log lido.
        assert game_log.character_context()["character"]["name"]["value"] is None
        path.unlink()
        fresh()
        got = campaign()
        assert got["status"] == "partial" and position(got) and str(path) not in json.dumps(got)
        with BuildFile(BUILD) as build:
            build.with_name(FILE).write_text(json.dumps(PLAN), encoding="utf-8")
            stage = game_log.build_progress()
        check(stage)
        assert stage["current_stage"]["value"]["title"] == "Ato 1" and stage["character"]["level"]["value"] == 5
        history.erase()
        fresh()
        try:
            campaign()
            raise AssertionError("respondeu sem log e sem histórico")
        except game_log.LogUnavailable:
            pass


def test_other_character():
    """Áreas de um trecho que se revela de outro saem; as do personagem seguido antes ficam."""
    with History(*PLAYED) as path:
        fresh()
        append(path, raw(login("11:00:00"), *go("11:01:00", "G3_3")))
        game_log.monitor.poll()
        assert "g3_3" in [r[1] for r in rows()]
        append(path, raw(level("11:02:00", "Beta", 30)))
        game_log.monitor.poll()
        assert "g3_3" not in [r[1] for r in rows()] and "Beta" not in [r[2] for r in rows()]
        append(path, raw(level("11:03:00", "Beta", 31)))  # Agora Beta é o personagem seguido.
        game_log.monitor.poll()
        got = rows()
        assert "g3_3" in [r[1] for r in got] and "g1_2" in [r[1] for r in got]
        assert {r[2] for r in got} == {None, "Alfa", "Beta"}
        path.unlink()
        fresh()
        got = campaign()
        assert got["character"]["name"]["value"] == "Beta"
        assert [v["area"]["id"] for v in got["visited_areas"]["value"]] == ["g3_3"]


def test_cut_stretch():
    """O log perdeu o começo do trecho, em que o personagem aparecia: as áreas dele ficam."""
    with History(*PLAYED) as path:
        fresh()
        game_log.monitor.poll()
        path.write_bytes(raw(*go("10:03:00", "G1_4", "Bosque"), level("10:06:00", "Amigo", 40)))
        fresh()
        game_log.monitor.poll()
        assert "g1_4" in [r[1] for r in rows()]


def test_retention_and_erase():
    old = (datetime.now() - timedelta(days=100)).strftime("%Y/%m/%d")
    with History(line("10:00:00", 'Generating level 3 area "G1_2" with seed 1', old), *PLAYED) as path:
        fresh()
        game_log.monitor.poll()
        assert len(rows()) == 7
        history.turn_on(2)
        assert len(history.load()) == 6, "leitura ignora a retenção"
        fresh()
        game_log.monitor.poll()
        assert len(rows()) == 6, "gravação não aplica a retenção"
        history.erase()
        assert rows() == [] and b"Alfa" not in history.history_path().read_bytes()
        fresh()
        game_log.monitor.poll()
        assert rows() == [], "o log devolveu o que foi apagado"
        history.turn_off()
        game_log.monitor.poll()
        assert not history.history_path().exists()


def test_broken():
    with History(*PLAYED):
        history.history_path().write_bytes(b"isto nao e um banco" * 100)
        fresh()
        got = campaign()
        assert got["status"] == "ok" and position(got) and got["history"]["origin"] == "unavailable"


def test_two_gateways():
    with History(*PLAYED) as path:
        monitors = [game_log.LogMonitor() for _ in range(6)]

        def work(monitor):
            for _ in range(15):
                monitor.poll()
        threads = [threading.Thread(target=work, args=(m,)) for m in monitors]
        for thread in threads:
            thread.start()
        for n in range(10):
            append(path, raw(line(f"10:2{n}:00", ": Alfa morreu.")))
        for thread in threads:
            thread.join()
        for monitor in monitors:
            monitor.poll()
        assert len(rows()) == 16, len(rows())


def test_cli():
    def cli(*args):
        done = subprocess.run([sys.executable, "-m", "exileintegration.persistence.history", *args], capture_output=True,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"}, cwd=HERE)
        assert done.returncode == 0, done.stderr.decode()
        return done.stdout.decode("utf-8")
    with History(*PLAYED, on=False):
        assert "desligado" in cli("status")
        assert "6 eventos" in cli("ligar", "--meses", "24") and "24 meses" in cli("status")
        assert "0 eventos" in cli("apagar")
        assert "removido" in cli("desligar") and not history.history_path().exists()


async def test_gateway():
    """O Gateway real grava sem nenhuma consulta e responde depois que o log some."""
    with History(*PLAYED) as path:
        listed, _ = await ask({}, [("get_character_context", {})])
        assert {t.name for t in listed} == BASE | NEW and len(listed) == 12
        assert len(rows()) == 6
        path.unlink()
        _, answers = await ask({}, [("get_campaign_progress", {}), ("get_character_context", {})])
        got, context = (json.loads(a.content[0].text) for a in answers)
        assert got["status"] == context["status"] == "partial" and got["history"]["value"] == 6


def real():
    os.environ["EXILE_HISTORY"] = str(Path(tempfile.mkdtemp()) / "history.db")
    fresh()
    off = game_log.campaign_progress(), game_log.build_progress()
    history.turn_on()
    began = time.perf_counter()
    fresh()
    on = game_log.campaign_progress(), game_log.build_progress()
    print("importação e consultas:", round((time.perf_counter() - began) * 1000), "ms;", history.status())
    fresh()
    os.environ["EXILE_CLIENT_LOG"] = os.environ["EXILE_HISTORY"] + ".ausente"
    gone = game_log.campaign_progress(), game_log.build_progress()
    skip = {"status", "source", "read_at", "log_window", "history", "error"}
    for a, b, c in zip(off, on, gone):
        for name in a.keys() - skip:
            assert a[name] == b[name], ("ligado", name)
            assert a[name] == c[name], ("sem o log", name)
    print("respostas iguais com o histórico desligado, ligado e sem o log")
    history.turn_off()
    Path(os.environ["EXILE_HISTORY"]).parent.rmdir()


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            result = test()
            if asyncio.iscoroutine(result):
                asyncio.run(result)
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        real()
