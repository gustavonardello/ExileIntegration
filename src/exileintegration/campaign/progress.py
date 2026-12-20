"""Progresso da campanha deduzido das áreas em que o personagem entrou.

Não conhece o Client.txt nem o formato das respostas. O log não registra missões, chefes
ou recompensas: entrar em uma área só prova a entrada.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path

from exileintegration.character.state import is_mine
from exileintegration.events.model import Area, EventType, GameEvent

GUIDE = Path(__file__).parent / "data" / "campaign_guide.json"
RE_ACT = re.compile(r"g(\d+)_")
ENDGAME_TOWN = "g_endgame_town"
FOLLOWING = 2  # Passos da rota mostrados depois do mais avançado.


@dataclass(frozen=True, slots=True)
class Step:
    id: str
    act: int
    area: str
    target: str | None
    title: str
    notes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Reward:
    act: int
    kind: str
    title: str
    area: str
    where: str
    how: str
    options: tuple[str, ...]
    warning: str | None


@dataclass(frozen=True, slots=True)
class Guide:
    name: str
    version: str
    license: str
    steps: tuple[Step, ...]
    rewards: tuple[Reward, ...]

    @property
    def acts(self) -> list[int]:
        return sorted({step.act for step in self.steps})


@cache
def load_guide() -> Guide:
    data = json.loads(GUIDE.read_text(encoding="utf-8"))
    return Guide(data["name"], data["version"], data["license"],
                 tuple(Step(**{**s, "notes": tuple(s["notes"])}) for s in data["steps"]),
                 tuple(Reward(**{**r, "options": tuple(r["options"])}) for r in data["rewards"]))


def act_of(area_id: str) -> int | None:
    """None em áreas sem ato: esconderijo, mapas e áreas de liga."""
    found = RE_ACT.match(area_id)
    return int(found.group(1)) if found else None


def is_town(area_id: str) -> bool:
    return area_id.endswith("_town")


@dataclass(slots=True)
class Visit:
    area: Area  # A da entrada mais recente.
    first_at: datetime
    last_at: datetime
    entries: int = 1
    confirmed: bool = False  # Alguma entrada é de um trecho que tem nível ou morte do personagem.


@dataclass(frozen=True, slots=True)
class Objective:
    reason: str  # last_area, route_position ou following.
    step: Step


@dataclass(frozen=True, slots=True)
class Progress:
    visits: dict[str, Visit]  # Só áreas da campanha.
    act: int | None = None  # Ato da última área da campanha.
    act_area: str | None = None
    position: Step | None = None  # Passo mais avançado da rota cuja área foi visitada.
    beyond_guide: bool = False  # Já esteve em ato que a rota não cobre.
    objectives: tuple[Objective, ...] = ()
    unvisited: tuple[Step, ...] = ()  # Passos anteriores à posição em área nunca visitada.


def own_entries(events: list[GameEvent], name: str | None, name_configured: bool) -> list[tuple[GameEvent, bool]]:
    """Entradas em áreas que podem ser do personagem, e se há confirmação disso.

    O log não diz quem entrou na área. Cada trecho entre logins é de um só personagem:
    nível ou morte dele confirma o trecho; só de outros, o descarta; sem nenhum, fica em dúvida.
    """
    start = 0
    for i, event in enumerate(events):
        if event.type is EventType.LEVEL and event.level <= 2 and is_mine(event, name):
            # Personagem recém-criado: nada antes da primeira área é dele.
            start = next((k for k in range(i, -1, -1) if events[k].type is EventType.AREA
                          and events[k].area.id == "g1_1"), start)
    stretches = [[]]
    for event in events[start:]:
        if event.type in (EventType.LOGIN, EventType.GAME_OPENED):
            stretches.append([])
        stretches[-1].append(event)
    out = []
    for stretch in stretches:
        named = [is_mine(e, name) for e in stretch if e.character is not None]
        if named and not any(named):
            continue
        confirmed = name_configured or any(named)
        out += [(e, confirmed) for e in stretch if e.type is EventType.AREA]
    return out


def step_here(steps: tuple[Step, ...], area_id: str, visited) -> Step | None:
    """Passo da última área: o primeiro que leva a uma área ainda não visitada; sem ele, o último.

    Uma cidade aparece em muitos passos; se todos os destinos já foram visitados, nenhum serve.
    """
    here = [step for step in steps if step.area == area_id]
    ahead = next((step for step in here if step.target not in visited), None)
    return ahead or (here[-1] if here and not is_town(area_id) else None)


def infer_progress(events: list[GameEvent], name: str | None, name_configured: bool = False,
                   guide: Guide | None = None) -> Progress:
    guide = guide or load_guide()
    visits, act, act_area, beyond = {}, None, None, False
    for event, confirmed in own_entries(events, name, name_configured):
        area = event.area
        number = act_of(area.id)
        if area.id == ENDGAME_TOWN or number is not None and number > guide.acts[-1]:
            beyond = True
        if number is None:
            continue
        act, act_area = number, area.id
        if visit := visits.get(area.id):
            visit.area, visit.last_at = area, event.occurred_at
            visit.entries += 1
            visit.confirmed |= confirmed
        else:
            visits[area.id] = Visit(area, event.occurred_at, event.occurred_at, confirmed=confirmed)

    # Vale a primeira aparição de cada área na rota: voltar à cidade ou a uma área não avança.
    first = {}
    for i, step in enumerate(guide.steps):
        first.setdefault(step.area, i)
    reached = max((first[area] for area in visits if area in first), default=None)
    if reached is None or beyond:
        return Progress(visits, act, act_area, beyond_guide=beyond)

    position = guide.steps[reached]
    found = []
    if here := step_here(guide.steps, act_area, visits):
        found.append(Objective("last_area", here))
    found.append(Objective("route_position", position))
    found += [Objective("following", step) for step in guide.steps[reached + 1:reached + 1 + FOLLOWING]]
    objectives = {}
    for item in found:
        objectives.setdefault(item.step.id, item)
    unvisited = {}
    for step in guide.steps[:reached]:
        if step.area not in visits:
            unvisited.setdefault(step.area, step)
    return Progress(visits, act, act_area, position, False, tuple(objectives.values()), tuple(unvisited.values()))
