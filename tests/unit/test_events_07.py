"""Etapa 07: modelo canônico de eventos e conversão a partir do Client.txt.

Com --real, confere também o log desta máquina, sem gravar seu conteúdo.
Com --antes ARQUIVO, compara os eventos com os de outra versão do game_log.py.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import support  # noqa: E402  (src/, scripts/ e pastas de testes no sys.path)

import importlib.util
import json
import random
import time
from collections import Counter
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone

from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.events.model import Area, EventType, GameEvent, LocalizedText, Origin
from test_game_log_05 import CLOSE, Log, area, level, line, login, opening

NOW = datetime(2026, 12, 17, tzinfo=timezone.utc)
HERE = Area("g1_2", 2, LocalizedText("Clearfell"))


def timeline(*lines):
    with Log(*lines):
        return game_log.Snapshot().timeline


def test_model():
    """Aceita eventos de qualquer fonte e recusa os incoerentes."""
    GameEvent(EventType.LEVEL, NOW, "outra_fonte", character="Alfa", level=100)
    for bad in (dict(type=EventType.AREA), dict(type=EventType.DEATH), dict(type=EventType.LEVEL, character="Alfa"),
                dict(type=EventType.LEVEL, character="Alfa", level=0), dict(type=EventType.LOGIN, area=HERE),
                dict(type=EventType.AREA, area=HERE, character="Alfa"), dict(type=EventType.LOGIN, level=3),
                dict(type=EventType.LOGIN, occurred_at=datetime(2026, 12, 17))):
        try:
            GameEvent(**{"occurred_at": NOW, "source": "teste", **bad})
        except ValueError:
            continue
        raise AssertionError(bad)
    try:
        HERE.id = "x"
    except FrozenInstanceError:
        return
    raise AssertionError("evento mutável")


def test_conversion():
    got = timeline(opening(), login(), *area("10:01:00", "C_G1_7", 7, "O Cemitério dos Eternos"),
                   level("10:02:00", "Alfa", 9), line("10:03:00", ": Alfa morreu."), CLOSE, opening("13:00:00"),
                   line("13:01:00", ": Alfa morreu."))
    assert [e.type for e in got] == ["game_opened", "login", "area", "level", "death", "game_closed",
                                     "game_opened", "death"]
    place = Area("g1_7", 7, LocalizedText("O Cemitério dos Eternos", "pt-BR"))
    assert [e.area for e in got] == [None, None, place, place, place, None, None, None]
    assert [e.area_origin for e in got[2:5]] == [Origin.OBSERVED, Origin.INFERRED, Origin.INFERRED]
    assert got[7].area_origin is Origin.UNAVAILABLE
    assert got[3].level == 9 and got[3].class_label == LocalizedText("Bruxa", "pt-BR")
    assert {e.source for e in got} == {"client_log"} and all(e.occurred_at.utcoffset() is not None for e in got)
    assert got[4].occurred_at - got[3].occurred_at == timedelta(minutes=1)
    assert timeline(line("10:00:00", ": Alfa morreu.", day="2026/13/45")) == [], "data impossível"


def test_language():
    """O idioma vem das mensagens da mesma execução do jogo e não é chutado."""
    def languages(*lines):
        return [e.area.name.language for e in timeline(*lines) if e.type is EventType.AREA]
    pt = [opening(), *area("10:01:00", "G1_2", 2, "Clearfell"), level("10:02:00", "Alfa", 5)]
    en = [opening("11:00:00"), *area("11:01:00", "G1_4", 4, "The Grelwood"), line("11:02:00", ": Alfa has been slain.")]
    quiet = [opening("12:00:00"), *area("12:01:00", "G1_5", 5, "The Red Vale")]
    assert languages(*pt, *en, *quiet) == ["pt-BR", "en", None]
    assert languages(*pt, *quiet) == ["pt-BR", "pt-BR"] and languages(*quiet) == [None]
    assert languages(*pt, line("10:03:00", ": Alfa has been slain.")) == [None]
    for tag, tail in (("es", "es ahora nivel"), ("de", "ist jetzt Stufe"), ("zh-TW", "現在等級")):
        assert timeline(level("10:00:00", "Alfa", 33, tail))[0].class_label.language == tag


def test_contract():
    """Formato exato das respostas das ferramentas: Etapa 05, com os acréscimos da Etapa 08."""
    lines = [opening(), login(), *area("10:01:00", "G1_2", 2, "Clearfell"), level("10:02:00", "Alfa", 5),
             line("10:03:00", ": Alfa morreu."), level("10:04:00", "Estranho", 40)]

    def at(clock):
        return datetime.strptime("2026/12/16 " + clock, "%Y/%m/%d %H:%M:%S").astimezone().isoformat()
    place = {"id": "g1_2", "name": "Clearfell", "level": 2}
    with Log(*lines):
        got, events = game_log.character_context(), game_log.recent_events()
    assert json.loads(json.dumps(events["events"])) == [
        {"type": "death", "observed_at": at("10:03:00"), "character": "Alfa", "inferred_area": place},
        {"type": "level", "observed_at": at("10:02:00"), "character": "Alfa", "class_label": "Bruxa", "level": 5,
         "inferred_area": place},
        {"type": "area", "observed_at": at("10:01:00"), "area": place},
        {"type": "login", "observed_at": at("10:00:10")}, {"type": "game_opened", "observed_at": at("10:00:00")}]
    window = {"starts_at": at("10:00:00"), "last_entry_at": at("10:04:00"), "truncated": False}
    assert events["log_window"] == got["log_window"] == window
    assert list(events) == ["status", "source", "read_at", "log_window", "origin", "note", "event_type",
                            "total_in_window", "omitted_other_characters", "events"]
    assert list(got) == ["status", "source", "read_at", "log_window", "session", "character", "current_area",
                         "last_area", "deaths_in_window", "unavailable", "area_history", "recent_deaths", "build"]
    assert got["current_area"] == got["last_area"] == {"value": place, "origin": "observed",
                                                       "observed_at": at("10:01:00"), "source": "client_log"}
    assert got["character"]["level"] == {"value": 5, "origin": "observed", "observed_at": at("10:02:00"),
                                         "note": "Última subida de nível registrada neste computador.",
                                         "source": "client_log"}


def answers(module):
    """Respostas de get_recent_game_events, como texto e sem o horário da leitura."""
    out = [module.recent_events(kind, 100) for kind in ("all", "area", "level", "death", "session")]
    for answer in out:
        answer.pop("read_at")
    return json.dumps(out, ensure_ascii=False)


def check_before(path):
    spec = importlib.util.spec_from_file_location("game_log_antes", path)
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    assert answers(old) == answers(game_log), "log real divergiu"
    rng = random.Random(7)
    for round_ in range(1000):
        lines = []
        for n in range(rng.randint(0, 25)):
            clock, who = f"10:{n:02}:00", rng.choice(["Alfa", "alfa", "Beta"])
            lines += rng.choice([[opening(clock)], [login(clock)], [line(clock, "Closing game gracefully")],
                                 area(clock, rng.choice(["G1_2", "C_G2_9_2_"]), 3, rng.choice([None, "Clearfell"])),
                                 [level(clock, who, rng.randint(0, 102), rng.choice(["chegou ao nível", "is now level"]))],
                                 [line(clock, f": {who} morreu.")], [line(clock, "#Fulano: oi")]])
        with Log(*lines, character=rng.choice(["", "", "beta"])):
            assert answers(old) == answers(game_log), (round_, lines)
    print("antes: log real e 1000 logs aleatórios com respostas idênticas")


def check_real():
    snap = game_log.Snapshot()
    assert len(snap.timeline) == len(snap.events)
    areas = [e.area for e in snap.timeline if e.type is EventType.AREA]
    print("real:", dict(Counter(e.type.value for e in snap.timeline)), "| idioma dos nomes de área:",
          dict(Counter(a.name.language if a.name else "sem nome" for a in areas)))
    records = (snap.events * (game_log.MAX_EVENTS // len(snap.events) + 1))[:game_log.MAX_EVENTS]
    for label, sample in (("log real", snap.events), ("limite de memória", records)):
        started = time.perf_counter()
        game_log.normalize(sample)
        print(f"conversão, {label}: {len(sample)} eventos em {(time.perf_counter() - started) * 1000:.1f} ms")


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(name, "pass", flush=True)
    if "--real" in sys.argv:
        check_real()
    if "--antes" in sys.argv:
        check_before(sys.argv[sys.argv.index("--antes") + 1])
