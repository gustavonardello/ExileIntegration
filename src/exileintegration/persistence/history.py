"""Histórico local dos eventos do personagem, em SQLite.

Só existe se o usuário o ligar: sem o arquivo, nada é gravado nem criado. Guarda os
registros do log já interpretados, nunca linhas do log, chat ou nomes de outros jogadores.

Uso: python -m exileintegration.persistence.history ligar [--meses N] | status | apagar | desligar
"""
import argparse
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from exileintegration.configuration import paths

DEFAULT = paths.DATA_DIR / "history.db"
MONTHS = 12
MAX_MONTHS = 120
BUSY_SECONDS = 2  # Cada cliente aberto tem seu Gateway, e todos gravam no mesmo arquivo.
STAMP = "%Y/%m/%d %H:%M:%S"  # O mesmo do log, em hora local: comparável como texto.
COLUMNS = ("at", "type", "area_id", "area_level", "area_name", "character", "class_label", "level", "language")
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, type TEXT NOT NULL,
    area_id TEXT NOT NULL DEFAULT '', area_level INTEGER, area_name TEXT,
    character TEXT, class_label TEXT, level INTEGER NOT NULL DEFAULT 0, language TEXT,
    UNIQUE (at, type, area_id, level));
"""


class HistoryError(Exception):
    """Histórico ilegível ou ocupado; a mensagem é segura para o cliente MCP."""


def history_path() -> Path | None:
    """None quando o log foi escolhido à mão sem um histórico próprio: não mistura os dois."""
    if manual := os.environ.get("EXILE_HISTORY", "").strip():
        return Path(manual)
    return None if os.environ.get("EXILE_CLIENT_LOG", "").strip() else DEFAULT


def enabled() -> bool:
    path = history_path()
    return path is not None and path.is_file()


def _connect(create: bool = False) -> sqlite3.Connection:
    path = history_path()
    # "rw" nunca cria o arquivo: ele pode ter sido desligado agora mesmo.
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode={'rwc' if create else 'rw'}", uri=True, timeout=BUSY_SECONDS)
    db.execute("PRAGMA secure_delete = ON")
    return db


def _cutoff(db: sqlite3.Connection) -> str:
    """Nada até este horário é guardado ou devolvido: retenção ou pedido de apagar, o mais recente."""
    settings = dict(db.execute("SELECT key, value FROM settings"))
    oldest = datetime.now() - timedelta(days=int(settings["months"]) * 365 / 12)
    return max(oldest.strftime(STAMP), settings.get("erased_until", ""))


def key(record: dict) -> tuple:
    """Identidade do evento: reler o mesmo log não o repete."""
    return record["at"], record["type"], record.get("area_id") or "", record.get("level") or 0


def _record(row: tuple) -> dict:
    found = dict(zip(COLUMNS, row))
    names = {"area": ("area_id", "area_level", "area_name"), "level": ("character", "class_label", "level", "language"),
             "death": ("character", "language")}.get(found["type"], ())
    return {"type": found["type"], "at": found["at"], **{name: found[name] for name in names}, "stored": True}


def load() -> list[dict]:
    if not enabled():
        return []
    try:
        with closing(_connect()) as db:
            rows = db.execute(f"SELECT {', '.join(COLUMNS)} FROM events WHERE at > ? ORDER BY at, id", (_cutoff(db),))
            return [_record(row) for row in rows]
    except (sqlite3.Error, KeyError, ValueError) as exc:
        raise HistoryError("histórico local não pôde ser lido") from exc


def merge(stored: list[dict], live: list[dict]) -> list[dict]:
    """O log vale sobre o histórico, que só acrescenta o que já não está nele."""
    known = {key(record) for record in live}
    extra = [record for record in stored if key(record) not in known]
    return sorted(extra + live, key=lambda record: record["at"]) if extra else live


def split(records: list[dict], name: str | None) -> tuple[list[dict], list[tuple[str, str]]]:
    """O que guardar, e os intervalos jogados só por outro personagem.

    Cada trecho entre logins é de um só personagem, como em campaign.own_entries.
    """
    stretches = [[]]
    for record in records:
        if record["type"] in ("login", "game_opened"):
            stretches.append([])
        stretches[-1].append(record)
    keep, foreign = [], []
    for stretch in filter(None, stretches):
        mine = [r["character"].lower() == (name or "").lower() for r in stretch if r.get("character")]
        theirs = bool(mine) and not any(mine)
        if theirs:
            foreign.append((stretch[0]["at"], stretch[-1]["at"]))
        for record in stretch:
            who = record.get("character")
            if who.lower() == (name or "").lower() if who else not (theirs and record["type"] == "area"):
                keep.append(record)
    return keep, foreign


def save(records: list[dict], name: str | None) -> bool:
    """Guarda o que ainda não está no histórico. False se ele está desligado ou ocupado: tente depois."""
    if not enabled():
        return False
    keep, foreign = split(records, name)
    try:
        with closing(_connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            cutoff = _cutoff(db)
            db.execute("DELETE FROM events WHERE at <= ?", (cutoff,))
            for start, end in foreign:
                # Áreas guardadas antes de se saber que o trecho era de outro. Um trecho com nível ou
                # morte guardados é de um personagem seguido antes, e fica.
                db.execute("DELETE FROM events WHERE type = 'area' AND at BETWEEN ? AND ? AND NOT EXISTS "
                           "(SELECT 1 FROM events WHERE character IS NOT NULL AND at BETWEEN ? AND ?)",
                           (start, end, start, end))
            db.executemany(
                f"INSERT INTO events ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))}) "
                "ON CONFLICT (at, type, area_id, level) DO UPDATE SET area_name = excluded.area_name "
                "WHERE events.area_name IS NULL AND excluded.area_name IS NOT NULL",
                [tuple(r.get(c) or {"area_id": "", "level": 0}.get(c) for c in COLUMNS)
                 for r in keep if r["at"] > cutoff])
        return True
    except (sqlite3.Error, KeyError, ValueError):
        return False  # O histórico nunca impede a leitura do log.


def turn_on(months: int | None = None):
    path = history_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(_connect(create=True)) as db, db:
        db.executescript(SCHEMA)
        db.execute("INSERT OR IGNORE INTO settings VALUES ('months', ?)", (str(MONTHS),))
        if months:
            db.execute("UPDATE settings SET value = ? WHERE key = 'months'", (str(months),))


def erase():
    """Apaga tudo e impede que o log ainda existente devolva os eventos antigos."""
    with closing(_connect()) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM events")
            db.execute("INSERT OR REPLACE INTO settings VALUES ('erased_until', ?)", (datetime.now().strftime(STAMP),))
        db.execute("VACUUM")


def turn_off():
    for attempt in range(10):
        try:
            history_path().unlink(missing_ok=True)
            return
        except PermissionError:  # Um Gateway está gravando neste instante.
            if attempt == 9:
                raise
            time.sleep(0.3)


def status() -> dict:
    with closing(_connect()) as db:
        total, first, last = db.execute("SELECT COUNT(*), MIN(at), MAX(at) FROM events").fetchone()
        settings = dict(db.execute("SELECT key, value FROM settings"))
    return {"total": total, "first": first, "last": last, "months": int(settings["months"]),
            "erased_until": settings.get("erased_until"), "bytes": history_path().stat().st_size}


def main():
    parser = argparse.ArgumentParser(description="Histórico local do ExileIntegration")
    commands = parser.add_subparsers(dest="command", required=True)
    on = commands.add_parser("ligar", help="cria o histórico e importa o log atual; repetir só muda a retenção")
    on.add_argument("--meses", type=int, choices=range(1, MAX_MONTHS + 1), metavar=f"1-{MAX_MONTHS}",
                    help=f"por quanto tempo guardar (padrão: {MONTHS})")
    commands.add_parser("status", help="mostra quantos eventos há e de que período")
    commands.add_parser("apagar", help="apaga todos os eventos e continua registrando os novos")
    commands.add_parser("desligar", help="apaga o arquivo e para de registrar")
    args = parser.parse_args()
    if history_path() is None:
        parser.error("com EXILE_CLIENT_LOG definido, informe também EXILE_HISTORY")
    if args.command == "desligar":
        turn_off()
        print("Histórico desligado e arquivo removido.")
        return
    if args.command == "ligar":
        turn_on(args.meses)
        from exileintegration.integrations.game_logs import client_log as game_log
        try:
            game_log.monitor.poll()
        except game_log.LogUnavailable as exc:
            print(f"Aviso: {exc}. Os eventos serão guardados quando o log existir.")
    if not enabled():
        print("Histórico desligado.")
        return
    if args.command == "apagar":
        erase()
        print("Eventos apagados. Os que ainda estão no Client.txt não voltam para o histórico.")
    found = status()
    period = f", de {found['first']} a {found['last']}" if found["total"] else ""
    print(f"Histórico ligado: {found['total']} eventos{period}. Retenção: {found['months']} meses. "
          f"Tamanho: {found['bytes']} bytes.")


if __name__ == "__main__":
    try:
        main()
    except (sqlite3.Error, OSError) as exc:
        raise SystemExit(f"Não foi possível concluir: {type(exc).__name__}. Feche os clientes MCP e tente de novo.")
