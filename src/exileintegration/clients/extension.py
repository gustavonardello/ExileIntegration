"""Pacote de extensão (.mcpb) do Claude Desktop, alternativa ao cadastro no arquivo de configuração.

O pacote é pequeno e aponta para o Python e o código desta pasta: só funciona neste computador e enquanto o
programa estiver instalado. Por isso é gerado aqui, e não distribuído.
"""
import json
import os
import zipfile
from pathlib import Path

from exileintegration import __version__
from exileintegration.configuration import paths

FILE = "ExileIntegration.mcpb"
ENTRY = "server/main.py"
MAIN = '''"""Inicia o ExileIntegration instalado neste computador."""
from exileintegration.mcp.server.app import main

if __name__ == "__main__":
    main()
'''


def manifest() -> dict:
    return {
        "manifest_version": "0.3",
        "name": "exileintegration",
        "display_name": "ExileIntegration",
        "version": __version__,
        "description": "Contexto do seu personagem no Path of Exile 2, somente leitura.",
        "long_description": "Usa o ExileIntegration já instalado neste computador. O que o Claude consultar vai para a "
                            "Anthropic. This product isn't affiliated with or endorsed by Grinding Gear Games in any way.",
        "author": {"name": "ExileIntegration contributors"},
        "license": "MIT",
        "server": {"type": "python", "entry_point": ENTRY,
                   "mcp_config": {"command": str(paths.PYTHON),
                                  "args": ["${__dirname}/" + ENTRY, "--transport", "stdio"], "env": {}}},
        "tools_generated": True,
        "compatibility": {"platforms": ["win32"]},
    }


def build(target: Path) -> Path:
    partial = target.with_name(target.name + ".tmp")
    with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("manifest.json", json.dumps(manifest(), ensure_ascii=False, indent=2))
        package.writestr(ENTRY, MAIN)
    os.replace(partial, target)
    return target
