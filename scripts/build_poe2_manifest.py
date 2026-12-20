"""Grava os hashes da cópia do POE2-MCP. Rodar só depois de trocar a cópia de propósito.

Uso, da raiz do projeto:  .\\.venv\\Scripts\\python.exe scripts\\build_poe2_manifest.py
"""
import json

from exileintegration.configuration import paths
from exileintegration.diagnostics.environment import MANIFEST, digest, runtime_files

files = {name: digest(path) for name, path in sorted(runtime_files(paths.POE2_RUNTIME).items())}
release = json.loads(paths.POE2_VERSION.read_text(encoding="utf-8")).get("released_as")
MANIFEST.write_text(json.dumps({"project": "poe2-mcp", "data_release": release, "files": files}, indent=1) + "\n",
                    encoding="utf-8", newline="\n")
print(f"{len(files)} arquivos em {MANIFEST}")
