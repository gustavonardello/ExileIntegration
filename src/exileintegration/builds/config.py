"""Build definida pelo usuário em um arquivo local. Somente leitura.

É um plano: nunca comprova o que o personagem tem equipado.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path
from exileintegration.configuration import paths

DEFAULT = paths.CONFIG_DIR / "build.json"
MAX_BYTES = 16 * 1024
MAX_SKILLS = 20
MAX_TEXT = 200
TEXTS = ("name", "character", "target_ascendancy", "reference")


class BuildInvalid(Exception):
    """Arquivo ilegível ou com campo inválido; a mensagem é segura para o cliente MCP."""


@dataclass(frozen=True, slots=True)
class Build:
    name: str
    character: str | None = None  # Personagem da build; sem ele, vale para qualquer um.
    target_ascendancy: str | None = None
    main_skills: tuple[str, ...] = ()
    reference: str | None = None


def _text(value, key: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > MAX_TEXT or not value.isprintable():
        raise BuildInvalid(f"campo {key} precisa ser um texto de até {MAX_TEXT} caracteres, em uma linha")
    return value.strip()


def build_path() -> Path:
    manual = os.environ.get("EXILE_BUILD_FILE", "").strip()
    return Path(manual) if manual else DEFAULT


def read_json(path: Path, max_bytes: int) -> dict:
    """Objeto JSON de um arquivo do usuário. FileNotFoundError fica para quem chama."""
    try:
        with path.open("rb") as source:
            raw = source.read(max_bytes + 1)
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise BuildInvalid("arquivo não pôde ser lido") from exc
    if len(raw) > max_bytes:
        raise BuildInvalid("arquivo grande demais")
    try:
        data = json.loads(raw.decode("utf-8-sig"))  # O PowerShell pode gravar com BOM.
    except (ValueError, RecursionError) as exc:
        raise BuildInvalid("arquivo não é um JSON válido em UTF-8") from exc
    if not isinstance(data, dict) or "name" not in data:
        raise BuildInvalid("campo name é obrigatório")
    return data


def load_build() -> Build | None:
    """None quando não há arquivo. Campo desconhecido é erro, para não ignorar um nome digitado errado."""
    path = build_path()
    try:
        data = read_json(path, MAX_BYTES)
    except FileNotFoundError:
        if path != DEFAULT:
            raise BuildInvalid("arquivo definido em EXILE_BUILD_FILE não encontrado") from None
        return None
    if set(data) - {*TEXTS, "main_skills"}:
        raise BuildInvalid("há campo desconhecido; use apenas " + ", ".join((*TEXTS, "main_skills")))
    skills = data.get("main_skills") or []
    if not isinstance(skills, list) or len(skills) > MAX_SKILLS:
        raise BuildInvalid(f"campo main_skills precisa ser uma lista de até {MAX_SKILLS} habilidades")
    texts = {key: _text(data[key], key) for key in TEXTS if key == "name" or data.get(key) is not None}
    return Build(**texts, main_skills=tuple(_text(skill, "main_skills") for skill in skills))
