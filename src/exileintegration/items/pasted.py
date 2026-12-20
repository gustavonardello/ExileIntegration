"""Item copiado no jogo com Ctrl+C e colado pelo usuário na janela.

O texto vem no idioma do jogo, então nada depende das palavras: só da estrutura (cabeçalho e blocos
separados por traços). O programa nunca lê a área de transferência sozinho.
"""
import re

MAX_TEXT = 8 * 1024
MAX_LINES = 120
RE_SEPARATOR = re.compile(r"^-{4,}$")


class ItemInvalid(Exception):
    """Texto que não é um item copiado do jogo; a mensagem é segura para mostrar."""


def parse(text: str) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ItemInvalid("cole o texto de um item copiado no jogo com Ctrl+C")
    if len(text) > MAX_TEXT:
        raise ItemInvalid("texto grande demais para um item")
    text = "".join(c for c in text.replace("\r\n", "\n").replace("\ufeff", "") if c == "\n" or c.isprintable())
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    cut = next((i for i, line in enumerate(lines) if RE_SEPARATOR.match(line)), 0)
    header = lines[:cut]
    # "Item Class: X" e "Rarity: X" no idioma do jogo; depois o nome e, nos raros e únicos, a base.
    fields = 0
    while fields < min(2, len(header)) and ": " in header[fields]:
        fields += 1
    names = header[fields:]
    if not fields or not 1 <= len(names) <= 3 or len(lines) > MAX_LINES:
        raise ItemInvalid("não parece um item copiado do jogo; passe o mouse no item, use Ctrl+C e cole aqui um por vez")
    return {"name": names[0], "base": names[1] if len(names) > 1 else None, "text": "\n".join(lines)}
