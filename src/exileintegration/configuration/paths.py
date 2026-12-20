"""Pastas que o Gateway lê e grava, num lugar só.

Na pasta do projeto o Python é o da .venv; no programa instalado (Etapa 20) é o que vem junto, em python/. Nos
dois casos tudo fica dentro da mesma pasta. As variáveis de ambiente de cada módulo (EXILE_HISTORY, EXILE_BUILD_FILE, EXILE_CLIENT_LOG...) continuam valendo.
"""
from pathlib import Path

# src/exileintegration/configuration/paths.py -> raiz do projeto
ROOT = Path(__file__).resolve().parents[3]
# O instalador põe um Python próprio ao lado de src/; a pasta do projeto usa a .venv.
INSTALLED = (ROOT / "python" / "python.exe").is_file()
PYTHON = ROOT / "python" / "python.exe" if INSTALLED else ROOT / ".venv" / "Scripts" / "python.exe"
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
EVIDENCE_DIR = ROOT / "evidence"
# Cópia isolada do POE2-MCP (AGPL), sempre baixada à parte.
POE2_RUNTIME = ROOT / "poe2-mcp" / "runtime" if INSTALLED else ROOT / "poc" / "poe2-mcp" / "runtime"
POE2_GAME_DATA = POE2_RUNTIME / "data" / "game"
POE2_VERSION = POE2_GAME_DATA / "version.json"
PASSIVE_TREE = POE2_GAME_DATA / "passive_tree" / "tree.json"
# Etapa 18: extrator dos arquivos do jogo (Node) e cópias das bases trocadas.
EXTRACTOR = ROOT / "tools" / "pathofexile-dat"
BASE_BACKUPS = DATA_DIR / "base-backups"
BASE_CHECK = DATA_DIR / "catalog-check.json"
