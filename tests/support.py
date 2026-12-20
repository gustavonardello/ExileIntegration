"""Apoio comum às suítes: caminhos do projeto e como iniciar o Gateway em processo filho.

O pacote exileintegration é importável pela .venv (src/ cadastrado em site-packages). Este módulo
também põe src/, scripts/ e as pastas de testes no sys.path, para as suítes rodarem mesmo sem esse cadastro.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT / "src", ROOT / "scripts", ROOT / "tests" / "unit", ROOT / "tests" / "integration"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

(ROOT / "evidence").mkdir(exist_ok=True)  # Saídas das suítes; não versionada.

# Argumentos do interpretador para iniciar o Gateway, como o cadastro dos clientes MCP faz.
SERVER = ["-m", "exileintegration"]
STDIO = [*SERVER, "--transport", "stdio"]
HTTP = [*SERVER, "--transport", "streamable-http"]
# Prelúdio de "python -c": m é o módulo da sessão com o POE2-MCP, onde ficam RUNTIME, CALL_TIMEOUT e
# ClientSession, que as variantes de teste alteram antes de iniciar o Gateway de verdade.
PRELUDE = (f"import sys; sys.path.insert(0, {str(ROOT / 'src')!r}); "
           "from exileintegration.integrations.poe2_mcp import backend as m; "
           "from exileintegration.configuration.paths import ROOT")
START = "from exileintegration.mcp.server.app import main; sys.argv=['exileintegration','--transport','stdio']; main()"


def variant(changes: str) -> list[str]:
    """Gateway real por stdio, com alterações de teste aplicadas antes (código Python sobre m)."""
    return ["-c", PRELUDE + "\n" + changes + "\n" + START]
