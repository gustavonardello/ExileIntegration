"""Modelo canônico dos eventos do jogo, independente de onde foram lidos.

Cada fonte converte seus registros para GameEvent; quem consome os eventos não
conhece o formato da fonte.
"""
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class EventType(StrEnum):
    AREA = "area"  # Entrada em uma área.
    LEVEL = "level"
    DEATH = "death"
    LOGIN = "login"  # Conexão com a tela de login.
    GAME_OPENED = "game_opened"
    GAME_CLOSED = "game_closed"


class Origin(StrEnum):
    OBSERVED = "observed"  # Está escrito na fonte.
    CONFIGURED = "configured"  # Definido pelo usuário.
    IMPORTED = "imported"  # Veio de um guia ou build externa.
    INFERRED = "inferred"  # Deduzido de outros dados.
    UNVERIFIED = "unverified"  # Já foi observado, mas não há confirmação de que ainda valha.
    UNAVAILABLE = "unavailable"  # A fonte não permite saber.


@dataclass(frozen=True, slots=True)
class LocalizedText:
    """Texto exibido pelo jogo. O idioma é sempre dedução; None quando não há evidência."""
    text: str
    language: str | None = None  # "pt-BR", "en", ...


@dataclass(frozen=True, slots=True)
class Area:
    """A identidade é o id, igual em todos os idiomas; o nome é só para exibição."""
    id: str
    level: int
    name: LocalizedText | None = None


@dataclass(frozen=True, slots=True)
class GameEvent:
    """Fato observado na fonte. Só a área de um nível ou morte é dedução (ver area_origin).

    character é quem o evento cita, que pode ser outro membro do grupo: decidir
    qual é o personagem do jogador cabe a quem consome.
    """
    type: EventType
    occurred_at: datetime
    source: str
    area: Area | None = None
    character: str | None = None
    class_label: LocalizedText | None = None
    level: int | None = None  # Nível do personagem; o da área está em area.level.

    def __post_init__(self):
        if self.occurred_at.utcoffset() is None:
            raise ValueError("occurred_at precisa de fuso")
        if (self.type is EventType.AREA and self.area is None
                or (self.type in (EventType.LEVEL, EventType.DEATH)) != (self.character is not None)
                or (self.type is EventType.LEVEL) != (self.level is not None)
                or self.is_session and self.area is not None):
            raise ValueError(f"campos incompatíveis com o evento {self.type}")
        if self.level is not None and not 1 <= self.level <= 100:
            raise ValueError("nível fora de 1 a 100")

    @property
    def is_session(self) -> bool:
        return self.type in (EventType.LOGIN, EventType.GAME_OPENED, EventType.GAME_CLOSED)

    @property
    def area_origin(self) -> Origin:
        if self.area is None:
            return Origin.UNAVAILABLE
        return Origin.OBSERVED if self.type is EventType.AREA else Origin.INFERRED
