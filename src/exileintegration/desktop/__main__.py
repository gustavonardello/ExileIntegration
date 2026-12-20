"""python -m exileintegration.desktop: abre a janela do ExileIntegration.

A janela usa o WebView2 do Windows por meio do pywebview (extra "desktop" do pyproject). A página é
local (web/index.html), sem acesso à internet, e conversa com o núcleo só pela classe Api.
"""
import sys
from pathlib import Path

from exileintegration import __version__
from exileintegration.desktop.api import Api

PAGE = Path(__file__).resolve().parent / "web" / "index.html"
TITLE = f"ExileIntegration {__version__}"


def alert(message: str):
    """Aviso mesmo sem WebView2 ou pywebview: caixa de mensagem do Windows, ou o terminal."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, TITLE, 0x10)
    except (ImportError, AttributeError, OSError):
        print(message, file=sys.stderr)


def main() -> int:
    try:
        import webview
    except ImportError:
        alert("O pywebview não está instalado. Na pasta do projeto, rode:\n"
              ".\\.venv\\Scripts\\python.exe -m pip install pywebview==6.2.1")
        return 1
    webview.create_window(TITLE, url=PAGE.as_uri(), js_api=Api(), width=1180, height=800, min_size=(900, 600),
                          background_color="#14110f", text_select=True)
    try:
        webview.start(gui="edgechromium", private_mode=True, debug="--debug" in sys.argv)
    except Exception as exc:  # Sem o WebView2 Runtime, o pywebview não consegue abrir a janela.
        alert("Não foi possível abrir a janela. Confira se o Microsoft Edge WebView2 Runtime está instalado.\n\n"
              f"Detalhe: {type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
