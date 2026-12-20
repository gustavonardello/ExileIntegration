"""Estado consolidado do personagem, calculado a partir dos eventos canônicos.

Não conhece o Client.txt nem o formato das respostas.
"""
from dataclasses import dataclass

from exileintegration.events.model import EventType, GameEvent, Origin

SESSION_STATES = {EventType.AREA: "in_game", EventType.LOGIN: "login_screen",
                  EventType.GAME_OPENED: "starting", EventType.GAME_CLOSED: "closed"}


@dataclass(frozen=True, slots=True)
class CharacterState:
    name: str | None = None
    name_configured: bool = False
    session: GameEvent | None = None  # Último evento que mudou o estado da sessão.
    started: GameEvent | None = None  # Abertura da sessão atual ou, com o jogo fechado, da última.
    last_level: GameEvent | None = None
    areas: tuple[GameEvent, ...] = ()
    deaths: tuple[GameEvent, ...] = ()
    session_deaths: int = 0
    confirmed: bool = False  # Houve nível ou morte do personagem desde o último login.
    others: int = 0

    @property
    def status(self) -> str | None:
        return self.session and SESSION_STATES[self.session.type]

    @property
    def playing(self) -> bool:
        return self.status == "in_game"

    @property
    def identity_verified(self) -> bool:
        """Sem nome configurado nem sinal desde o login, o jogador pode ter trocado de personagem."""
        return self.name_configured or self.confirmed

    def identity_origin(self, origin: Origin) -> Origin:
        """Origem de um dado que só vale se o personagem for mesmo este."""
        return origin if self.identity_verified else Origin.UNVERIFIED


def is_mine(event: GameEvent, name: str | None) -> bool:
    return event.character is None or event.character.lower() == (name or "").lower()


def consolidate(events: list[GameEvent], name: str | None, name_configured: bool = False) -> CharacterState:
    session = started = last_level = None
    areas, deaths, others = [], [], set()
    session_deaths, confirmed = 0, False
    for event in events:
        if not is_mine(event, name):
            others.add(event.character.lower())
        elif event.type is EventType.LEVEL:
            confirmed, last_level = True, event
        elif event.type is EventType.DEATH:
            confirmed = True
            deaths.append(event)
            session_deaths += 1
        else:
            if event.type is EventType.GAME_OPENED:
                started, session_deaths = event, 0
            elif session and session.type is EventType.GAME_CLOSED:
                started, session_deaths = None, 0  # Nova sessão sem registro de abertura.
            if event.type is EventType.AREA:
                areas.append(event)
            elif event.type is not EventType.GAME_CLOSED:
                confirmed = False
            session = event
    return CharacterState(name, name_configured, session, started, last_level, tuple(areas), tuple(deaths),
                          session_deaths, confirmed, len(others))
