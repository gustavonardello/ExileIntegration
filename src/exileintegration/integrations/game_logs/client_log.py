"""Contexto observado do personagem, acompanhado no Client.txt do PoE2.

Somente leitura: não escreve no log nem interage com o processo do jogo.

As expressões de área, nível, morte e login, a correção de IDs de área e a regra
de troca de personagem foram portadas do Guia do Exilado (MIT, Copyright (c) 2026
Guia do Exilado contributors): main/src/host-files/log-watcher.cjs e
renderer/src/web/background/character-pick.ts. Ver THIRD_PARTY_NOTICES.md.
"""
import os
import re
import threading
import time
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path

from exileintegration.catalog import names as game_names
from exileintegration.persistence import history
from exileintegration.builds.config import BuildInvalid, load_build
from exileintegration.builds.plan import Stage, changes, current_index, find_reached, load_plan
from exileintegration.campaign.progress import Step, act_of, infer_progress, load_guide
from exileintegration.character.state import CharacterState, consolidate, is_mine
from exileintegration.events.model import Area, EventType, GameEvent, LocalizedText, Origin
from exileintegration.builds.pob import load_pob

SOURCE = "client_log"
USER = "user_configuration"
HISTORY = "local_history"  # Observado no log e guardado pelo Gateway.
AREA_HISTORY = 10  # Itens no contexto; get_recent_game_events dá mais.
DEATH_HISTORY = 5
# O log cresce sem limite; a primeira leitura pega só o final. A truncagem é informada na resposta.
WINDOW_BYTES = 8 * 1024 * 1024
MAX_EVENTS = 20_000  # Limite de memória; os mais antigos saem e a truncagem é informada.
POLL_SECONDS = 2
REDISCOVER_SECONDS = 60  # Procurar a instalação custa mais que ler; não se repete a cada ciclo.
MARK_BYTES = 256
UNAVAILABLE = ["equipment", "inventory", "equipped_gems", "passive_tree", "attributes",
               "resistances", "dps", "completed_quests"]

# Ancoradas no primeiro "]" (fim do cabeçalho): texto de chat não imita um evento.
HEAD = r"^[^\]]*\] "
RE_AREA = re.compile(HEAD + r'Generating level (\d+) area "([^"]{1,80})"')
LEVEL_TAILS = {"en": r" is now level (\d+)", "pt-BR": r" chegou ao nível (\d+)", "es": r" es ahora nivel (\d+)",
               "de": r" ist jetzt Stufe (\d+)", "fr": r" vient de passer au niveau (\d+)",
               "ru": r" достигает (\d+) уровня", "ja": r"は現在レベル(\d+)です",
               "ko": r"의 레벨이 (\d+)이\(가\) 되었습니다", "zh-TW": r" 現在等級 (\d+)"}
RE_LEVEL = re.compile(HEAD + r": ([^\s:]{1,40}) \(([^)]{1,40})\)(?:" + "|".join(LEVEL_TAILS.values()) + ")")
RE_DEATH = re.compile(HEAD + r": ([^\s:]{1,40}) (?:has been slain|has committed suicide|(morreu))\.?$")
RE_LOGIN = re.compile(HEAD + r"connected to [^ ]*\.login\.", re.IGNORECASE)
RE_OPEN = re.compile(r"^[\d/: ]*\*{5} LOG FILE OPENING")
RE_CLOSE = re.compile(HEAD + r"Closing game gracefully")
RE_SCENE = re.compile(HEAD + r"\[SCENE\] Set Source \[(.{1,80})\]$")
RE_TIME = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})")
BUGGED_IDS = {"c_g2_9_2_": "c_g2_9_2", "c_g3_16_": "c_g3_16"}


class LogUnavailable(Exception):
    """Client.txt ausente ou ilegível; a mensagem é segura para o cliente MCP."""


def parse_line(line: str) -> dict | None:
    stamp = RE_TIME.match(line)
    if not stamp:
        return None
    at = stamp.group(1)
    if m := RE_AREA.match(line):
        area = m.group(2).lower()
        area = re.sub(r"^c_(?=[gp]\d)", "", BUGGED_IDS.get(area, area))
        return {"type": "area", "at": at, "area_id": area, "area_level": int(m.group(1)), "area_name": None}
    if m := RE_LEVEL.match(line):
        language, level = next((lang, int(g)) for lang, g in zip(LEVEL_TAILS, m.groups()[2:]) if g)
        return {"type": "level", "at": at, "character": m.group(1), "class_label": m.group(2),
                "level": level, "language": language} if 1 <= level <= 100 else None
    if m := RE_DEATH.match(line):
        return {"type": "death", "at": at, "character": m.group(1),
                "language": "pt-BR" if m.group(2) else "en"}
    if m := RE_SCENE.match(line):
        return {"type": "scene", "at": at, "name": m.group(1)}
    for kind, pattern in (("login", RE_LOGIN), ("game_opened", RE_OPEN), ("game_closed", RE_CLOSE)):
        if pattern.match(line):
            return {"type": kind, "at": at}
    return None


class EventParser:
    """Eventos em ordem. O nome da área é o primeiro da linha [SCENE] após a entrada.

    Os seguintes são ignorados: abrir o mapa-múndi grava "Ato 1" na mesma linha.
    Guarda a área ainda sem nome, que pode chegar só na leitura seguinte.
    """

    def __init__(self):
        self.unnamed = None

    def feed(self, line: str) -> dict | None:
        event = parse_line(line)
        if event is None:
            return None
        if event["type"] == "scene":
            if self.unnamed and event["name"] not in ("(null)", "(unknown)"):
                self.unnamed["area_name"], self.unnamed = event["name"], None
            return None
        if event["type"] not in ("death", "level"):
            self.unnamed = event if event["type"] == "area" else None
        return event


def local_time(at: str | None) -> datetime | None:
    """O log usa a hora local, sem fuso; assume-se o fuso desta máquina."""
    try:
        return datetime.strptime(at, "%Y/%m/%d %H:%M:%S").astimezone() if at else None
    except (ValueError, OSError):
        return None


def area_languages(records: list[dict]) -> list[str | None]:
    """Idioma do nome de área em cada registro, deduzido das mensagens de nível e morte.

    Vale o da mesma execução do jogo; sem mensagens nela, o do log inteiro. Se houver
    mais de um idioma no trecho usado, fica None.
    """
    run, runs = 0, []
    for record in records:
        run += record["type"] == "game_opened"
        runs.append(run)
    seen = {}
    for number, record in zip(runs, records):
        if "language" in record:
            seen.setdefault(number, set()).add(record["language"])
    everything = set().union(*seen.values())
    only = {number: next(iter(found)) if len(found) == 1 else None
            for number in set(runs) for found in (seen.get(number, everything),)}
    return [only[number] for number in runs]


def normalize(records: list[dict]) -> list[GameEvent]:
    """Converte os registros do log no modelo canônico, na ordem do log."""
    events, area = [], None
    for record, language in zip(records, area_languages(records)):
        at = local_time(record["at"])
        if at is None:
            continue  # Data impossível: linha corrompida.
        kind = EventType(record["type"])
        if kind is EventType.AREA:
            name = record["area_name"]
            area = Area(record["area_id"], record["area_level"], LocalizedText(name, language) if name else None)
        elif kind in (EventType.LOGIN, EventType.GAME_OPENED):
            area = None
        label = record.get("class_label")
        event = GameEvent(kind, at, HISTORY if record.get("stored") else SOURCE, character=record.get("character"), level=record.get("level"),
                          class_label=LocalizedText(label, record["language"]) if label else None,
                          area=None if kind is EventType.GAME_CLOSED else area)
        events.append(event)
    return events


def pick_character(events: list[GameEvent], configured: str = "") -> str | None:
    """Personagem seguido. Membros do grupo também sobem de nível no mesmo log.

    Outro nome só assume se for novo (nível <= 2) ou se subir duas vezes seguidas
    depois da tela de login, regra do Guia do Exilado.
    """
    if configured:
        return configured
    current, after_login, streak_name, streak = None, False, None, 0
    for event in events:
        if event.type is EventType.LOGIN:
            after_login, streak_name, streak = True, None, 0
        elif event.type is EventType.LEVEL:
            name = event.character
            streak = streak + 1 if name == streak_name else 1
            streak_name = name
            if current in (None, name) or event.level <= 2 or (after_login and streak >= 2):
                current, after_login, streak_name, streak = name, False, None, 0
    return current


def steam_roots() -> list[Path]:
    roots = [Path(r"C:\Program Files (x86)\Steam"), Path(r"C:\Program Files\Steam")]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.insert(0, Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    for root in list(roots):
        try:
            text = (root / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        roots += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return roots


def find_log() -> Path:
    if manual := os.environ.get("EXILE_CLIENT_LOG", "").strip():
        return Path(manual)  # Escolha explícita: nunca trocada em silêncio por outra instalação.
    folders = [root / "steamapps/common/Path of Exile 2" for root in steam_roots()]
    folders += [Path(base) / "Grinding Gear Games/Path of Exile 2"
                for base in (r"C:\Program Files (x86)", r"C:\Program Files")]
    found = []
    for folder in folders:
        path = folder / "logs/Client.txt"
        try:
            found.append((path.stat().st_mtime, path))
        except OSError:
            continue
    if not found:
        raise LogUnavailable("Client.txt não encontrado; defina EXILE_CLIENT_LOG com o caminho do arquivo")
    return max(found)[1]


def save_history(records: list[dict]) -> bool:
    """Guarda os registros do personagem seguido, escolhido com o que o histórico já sabe."""
    try:
        known = history.merge(history.load(), records)
    except history.HistoryError:
        return False
    # O conjunto, e não só o log: um trecho entre logins pode já ter perdido o começo.
    return history.save(known, pick_character(normalize(known), os.environ.get("EXILE_CHARACTER", "").strip()))


class LogMonitor:
    """Acompanha o Client.txt lendo só o que foi acrescentado desde a última leitura.

    O arquivo é reaberto a cada ciclo: no Windows, mantê-lo aberto impediria o jogo
    ou o usuário de apagá-lo ou renomeá-lo, e o tamanho no diretório pode atrasar.
    """

    def __init__(self):
        self.lock = threading.Lock()
        self._stop = None
        self._found_at = 0.0
        self._reset(None)

    def _reset(self, path: Path | None):
        self.path = path
        self.events = []
        self.truncated = False
        self._unsaved = True  # Também enquanto o histórico está desligado.
        self.first_at = self.last_at = None
        self._rewind()

    def _rewind(self):
        """Volta ao início do arquivo, sem esquecer os eventos já observados."""
        self._file_id, self._offset, self._mark = None, 0, b""
        self._parser = EventParser()
        self._merge = bool(self.events)

    def poll(self, rediscover: bool = True):
        """Lê as linhas novas. Levanta LogUnavailable sem perder o que já foi observado."""
        with self.lock:
            self._poll(rediscover)

    def _poll(self, rediscover: bool):
        now = time.monotonic()
        if rediscover or self.path is None or now - self._found_at >= REDISCOVER_SECONDS:
            path = find_log()
            self._found_at = now
            if path != self.path:
                self._reset(path)  # Outra instalação é outro histórico.
        try:
            with self.path.open("rb") as source:
                self._read(source)
        except OSError as exc:
            raise LogUnavailable("Client.txt não pôde ser lido") from exc
        if self._unsaved and history.enabled():
            self._unsaved = not save_history(self.events)

    def _read(self, source):
        info = os.fstat(source.fileno())
        file_id = (info.st_dev, info.st_ino)
        size = source.seek(0, os.SEEK_END)
        if self._file_id is not None:
            # A marca são os últimos bytes lidos: denuncia também o arquivo que foi
            # esvaziado e já voltou a crescer além da posição anterior.
            source.seek(self._offset - len(self._mark))
            if (file_id != self._file_id or size < self._offset
                    or source.read(len(self._mark)) != self._mark):
                self._rewind()
        fresh = self._file_id is None
        start = max(0, size - WINDOW_BYTES) if fresh else self._offset
        source.seek(start)
        data = source.read(size - start)
        # O jogo pode estar no meio de uma escrita: a última linha só conta quando termina,
        # o que também impede partir um caractere UTF-8 ao meio.
        data = data[:data.rfind(b"\n") + 1]
        skipped = data.find(b"\n") + 1 if fresh and start else 0
        self._consume(data[skipped:].decode("utf-8", errors="replace"))
        if fresh and start:
            self.truncated = True
        self._file_id, self._offset = file_id, start + len(data)
        self._mark = (self._mark + data)[-MARK_BYTES:]

    def _consume(self, text: str):
        for line in text.removeprefix("\ufeff").split("\n"):
            line = line.removesuffix("\r")
            stamp = RE_TIME.match(line)
            if not stamp:
                continue
            self.last_at = stamp.group(1)
            if self._merge:
                # O arquivo novo pode repetir linhas do anterior; dali em diante vale o novo.
                self.events = [e for e in self.events if e["at"] < self.last_at]
                self._merge = False
            if self.first_at is None or self.last_at < self.first_at:
                self.first_at = self.last_at
            unnamed = self._parser.unnamed
            if event := self._parser.feed(line):
                self.events.append(event)
            if event or self._parser.unnamed is not unnamed:
                self._unsaved = True
        if len(self.events) > MAX_EVENTS:
            del self.events[:-MAX_EVENTS]
            self.first_at, self.truncated = self.events[0]["at"], True

    def start(self):
        """Acompanha em segundo plano até stop(); as consultas também leem o que faltar."""
        if self._stop is None:
            self._stop = threading.Event()
            threading.Thread(target=self._run, args=(self._stop,), name="client-log", daemon=True).start()

    def stop(self):
        if self._stop is not None:
            self._stop.set()
            self._stop = None

    def _run(self, stop: threading.Event):
        while not stop.is_set():
            # Sem log (jogo não instalado, arquivo apagado), tenta de novo no próximo ciclo.
            with suppress(LogUnavailable):
                self.poll(rediscover=False)
            stop.wait(POLL_SECONDS)


monitor = LogMonitor()


def iso(at: datetime | None) -> str | None:
    return at and at.isoformat()


class Snapshot:
    """Estado do monitor no momento da consulta, já com as linhas mais recentes.

    events são os registros do log; timeline, os mesmos eventos no modelo canônico.
    Com with_history, inclui os que já saíram do log e, se ele faltar, usa só o que foi guardado.
    """

    def __init__(self, with_history: bool = False):
        self.error = self.history = None
        with monitor.lock:
            try:
                monitor._poll(rediscover=True)
            except LogUnavailable as exc:
                if not (with_history and history.enabled()):
                    raise
                self.error = exc
            self.read_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
            self.truncated = monitor.truncated
            self.first_at, self.last_at = monitor.first_at, monitor.last_at
            # Cópias: o nome da última área ainda pode ser preenchido pelo monitor.
            self.events = [dict(event) for event in monitor.events]
        if with_history and history.enabled():
            self._add_history()
        self.timeline = normalize(self.events)
        wanted = os.environ.get("EXILE_CHARACTER", "").strip()
        self.configured = bool(wanted)
        self.name = pick_character(self.timeline, wanted)

    def _add_history(self):
        try:
            self.events = history.merge(history.load(), self.events)
        except history.HistoryError as exc:
            self.history = field(None, Origin.UNAVAILABLE, note=f"{exc}.")
        else:
            stored = [event for event in self.events if event.get("stored")]
            self.history = {
                **field(len(stored), Origin.OBSERVED, note="Eventos usados nesta resposta que já não estão no log "
                        "lido; foram observados nele antes e guardados neste computador."),
                "source": HISTORY, "starts_at": iso(local_time(stored[0]["at"])) if stored else None}
        if self.error and not self.events:
            raise self.error

    def mine(self, event: GameEvent) -> bool:
        return is_mine(event, self.name)

    def state(self) -> CharacterState:
        return consolidate(self.timeline, self.name, self.configured)

    def envelope(self) -> dict:
        out = {"status": "ok", "source": "Client.txt local, acompanhado pelo gateway", "read_at": self.read_at,
               "log_window": {"starts_at": iso(local_time(self.first_at)),
                              "last_entry_at": iso(local_time(self.last_at)), "truncated": self.truncated}}
        if self.error:
            out.update(status="partial", error=str(self.error))
        if self.history:
            out["history"] = self.history
        return out


def field(value, origin: Origin, at: datetime | None = None, note: str | None = None) -> dict:
    if value is None:
        origin = Origin.UNAVAILABLE
    out = {"value": value, "origin": origin.value}
    if at:
        out["observed_at"] = iso(at)
    if note:
        out["note"] = note
    return out


def area_value(area: Area | None) -> dict | None:
    return area and {"id": area.id, "name": area.name and area.name.text, "level": area.level}


def observed_state(state: CharacterState) -> dict:
    """Campos definidos na Etapa 05, antes dos acréscimos de character_context()."""
    if state.name_configured:
        name = field(state.name, Origin.CONFIGURED, note="Definido em EXILE_CHARACTER.")
    else:
        name = field(state.name, Origin.INFERRED, note="O log não diz qual personagem é o do jogador; nome escolhido "
                     "pelas subidas de nível. Defina EXILE_CHARACTER para fixá-lo.")
    last_level, deaths, playing = state.last_level, state.deaths, state.playing
    entry = state.areas[-1] if state.areas else None
    level_at = last_level and last_level.occurred_at
    state_at = state.session and state.session.occurred_at
    last_area = area_value(entry and entry.area)
    return {
        "session": field(state.status, Origin.INFERRED if playing else Origin.OBSERVED, state_at,
                         "Sem registro de fechamento; uma queda do jogo teria a mesma aparência." if playing else None),
        "character": {
            "name": name,
            "class_label": field(last_level and last_level.class_label.text, Origin.OBSERVED, level_at,
                                 "Texto do jogo; não separa classe de ascendência."),
            "level": field(last_level and last_level.level, Origin.OBSERVED, level_at,
                           "Última subida de nível registrada neste computador."),
            "seen_since_last_login": state.confirmed,
            "other_characters_in_log": state.others,
        },
        "current_area": field(last_area if playing else None, Origin.OBSERVED, state_at if playing else None,
                              None if playing else "Nenhuma área ativa segundo o log."),
        "last_area": field(last_area, Origin.OBSERVED, entry and entry.occurred_at),
        "deaths_in_window": {**field(len(deaths) if state.name else None, Origin.OBSERVED,
                                     note="Mortes na janela lida do log; não é o total do personagem."),
                             "last_at": iso(deaths[-1].occurred_at) if deaths else None},
        "unavailable": UNAVAILABLE,
    }


def build_context(name: str | None) -> dict:
    """Build do usuário. Arquivo inválido não impede o resto do contexto."""
    try:
        build = load_build()
    except BuildInvalid as exc:
        return field(None, Origin.UNAVAILABLE, note=f"Configuração da build inválida: {exc}.")
    if build is None:
        return field(None, Origin.UNAVAILABLE, note="Nenhuma build configurada.")
    if build.character and (name or "").lower() != build.character.lower():
        return field(None, Origin.UNAVAILABLE, note="A build configurada é de outro personagem."
                     if name else "A build configurada é de um personagem ainda não identificado.")
    return {**field({"name": build.name, "target_ascendancy": build.target_ascendancy,
                     "main_skills": list(build.main_skills), "reference": build.reference}, Origin.CONFIGURED,
                    note="Plano do usuário; não comprova ascendência, gemas ou equipamentos atuais."), "source": USER}


POB_NOTE = ("Plano exportado do Path of Building: gemas e árvore que o autor planejou. Não comprova o que o "
            "personagem tem; passive_tree e equipped_gems do personagem continuam indisponíveis.")


def pob_context(build: dict) -> dict:
    """Plano do Path of Building, se houver e se a build configurada for deste personagem."""
    if build["value"] is None:
        return field(None, Origin.UNAVAILABLE, note=build["note"])
    try:
        pob = load_pob()
    except BuildInvalid as exc:
        return field(None, Origin.UNAVAILABLE, note=f"Plano do Path of Building inválido: {exc}.")
    if pob is None:
        return field(None, Origin.UNAVAILABLE, note="Nenhuma build do Path of Building importada.")
    sets, trees = pob["skill_sets"], pob["trees"]
    active_set = next((s for s in sets if s.get("active")), sets[0] if sets else None)
    active_tree = next((t for t in trees if t.get("active")), trees[0] if trees else None)
    value = {"name": pob.get("name"), "imported_at": pob["imported"].get("at"), **(pob.get("meta") or {}),
             "skill_set": active_set, "tree": active_tree,
             "other_skill_sets": [s.get("title") for s in sets if s is not active_set] or None,
             "other_trees": [t.get("title") for t in trees if t is not active_tree] or None}
    return {**field(value, Origin.IMPORTED, note=POB_NOTE), "source": {"kind": "path_of_building",
            "current_patch_compatibility": "unverified"}}


def character_context() -> dict:
    """Contexto consolidado: o contrato da Etapa 05 com sessão detalhada, históricos e build.

    Sem log, devolve só o que foi configurado.
    """
    try:
        snap = Snapshot()
    except LogUnavailable as exc:
        wanted = os.environ.get("EXILE_CHARACTER", "").strip()
        state = CharacterState(wanted or None, bool(wanted))
        out = {"status": "partial", "error": str(exc), **observed_state(state)}
        out["deaths_in_window"] = {**field(None, Origin.UNAVAILABLE), "last_at": None}
    else:
        state = snap.state()
        out = {**snap.envelope(), **observed_state(state)}

    character = out["character"]
    if not state.identity_verified:
        for item in (character["name"], character["class_label"], character["level"], out["deaths_in_window"]):
            if item["value"] is not None:
                item["origin"] = Origin.UNVERIFIED.value
        if state.name:  # Uma vez só: vale para todos os campos não verificados.
            character["name"]["note"] += (" Sem nível ou morte desde o último login: o personagem em uso pode ser "
                                          "outro, e os campos unverified são deste.")

    started, closed = state.started, state.status == "closed"
    out["session"].update(
        started_at=field(iso(started and started.occurred_at), Origin.OBSERVED,
                         note=None if started else "Sem registro de abertura do jogo."),
        ended_at=field(iso(state.session.occurred_at) if closed else None, Origin.OBSERVED),
        deaths=field(state.session_deaths if started and state.name else None,
                     state.identity_origin(Origin.OBSERVED)))
    out["area_history"] = {
        **field([{"area": area_value(e.area), "entered_at": iso(e.occurred_at)}
                 for e in state.areas[::-1][:AREA_HISTORY]] or None, Origin.OBSERVED,
                note="Entradas mais recentes primeiro. O log não diz com qual personagem."),
        "total_in_window": len(state.areas)}
    out["recent_deaths"] = field(
        [{"observed_at": iso(e.occurred_at), "inferred_area": area_value(e.area)}
         for e in state.deaths[::-1][:DEATH_HISTORY]] or None, state.identity_origin(Origin.OBSERVED),
        note="A área é dedução: a última em que se entrou antes da morte.")
    for item in (out["session"], *(out["session"][k] for k in ("started_at", "ended_at", "deaths")),
                 character["name"], character["class_label"], character["level"], out["current_area"],
                 out["last_area"], out["deaths_in_window"], out["area_history"], out["recent_deaths"]):
        if item["value"] is not None:
            item["source"] = SOURCE
    if state.name_configured:
        character["name"]["source"] = USER
    out["build"] = build_context(state.name)
    out["unavailable"] = ["ascendancy", *UNAVAILABLE]
    return out


def recent_events(event_type: str = "all", limit: int = 20) -> dict:
    snap = Snapshot()
    chosen, omitted = [], 0
    for event in snap.timeline:
        if event_type not in ("all", "session" if event.is_session else event.type):
            continue
        if not snap.mine(event):
            omitted += 1
            continue
        item = {"type": event.type.value, "observed_at": iso(event.occurred_at)}
        if event.type is EventType.AREA:
            item["area"] = area_value(event.area)
        elif not event.is_session:
            item["character"] = event.character
            if event.type is EventType.LEVEL:
                item.update(class_label=event.class_label.text, level=event.level)
            item["inferred_area"] = area_value(event.area)
        chosen.append(item)
    return {**snap.envelope(), "origin": Origin.OBSERVED.value,
            "note": "inferred_area é dedução: a última área em que se entrou antes do evento.",
            "event_type": event_type, "total_in_window": len(chosen),
            "omitted_other_characters": omitted, "events": chosen[::-1][:limit]}


def campaign_progress() -> dict:
    """Progresso da campanha: o que o log permite deduzir, com as sugestões do guia importado."""
    snap = Snapshot(with_history=True)
    state, guide = snap.state(), load_guide()
    progress = infer_progress(snap.timeline, state.name, state.name_configured, guide)
    visits, position = progress.visits, progress.position

    def place(area_id: str) -> dict:
        """Nome do log quando a área foi visitada; senão, o dos arquivos do jogo."""
        visit, known = visits.get(area_id), game_names.area(area_id)
        seen = visit and visit.area.name and visit.area.name.text
        name = seen or (known and known["pt"])
        return {"id": area_id, "name": name, "name_en": known and known["en"],
                "name_origin": (Origin.OBSERVED if seen else Origin.IMPORTED if name else Origin.UNAVAILABLE).value}

    def origin(area_id: str | None, known: Origin) -> Origin:
        return known if area_id in visits and visits[area_id].confirmed else Origin.UNVERIFIED

    def brief(step: Step) -> dict:
        return {"step": step.id, "act": step.act, "area": place(step.area),
                "title": game_names.translate(step.title), "title_en": step.title}

    act = field(progress.act, origin(progress.act_area, Origin.INFERRED),
                progress.act_area and visits[progress.act_area].last_at, "Ato da última área da campanha visitada.")
    if position:
        note = ("Passo mais avançado da rota cuja área foi visitada. Não prova que os passos anteriores "
                "foram concluídos.")
    elif progress.beyond_guide:
        note = f"O personagem já passou do ato {guide.acts[-1]}, o último que a rota cobre."
    else:
        note = "Nenhuma área da rota visitada na janela lida do log."
    route = field(position and brief(position), origin(position and position.area, Origin.INFERRED),
                  position and visits[position.area].first_at, note)
    acts = {progress.act, position and position.act}
    seen = [{"area": area_value(v.area), "act": act_of(area_id), "first_entered_at": iso(v.first_at),
             "entries": v.entries, "origin": origin(area_id, Origin.OBSERVED).value}
            for area_id, v in visits.items() if act_of(area_id) in acts]
    return {
        **snap.envelope(),
        "character": {"name": field(state.name, Origin.CONFIGURED if state.name_configured else
                                    state.identity_origin(Origin.INFERRED))},
        "act": act,
        "route_position": route,
        "objectives": field(
            [{"reason": o.reason, **brief(o.step), "notes": [game_names.translate(n) for n in o.step.notes]} for o in progress.objectives] or None,
            Origin.IMPORTED, note="Sugestões da rota do guia. O log não diz quais já foram cumpridas."),
        "route_areas_without_visit": field(
            [brief(step) for step in progress.unvisited] or None, Origin.INFERRED,
            note="Áreas anteriores da rota sem entrada registrada: podem ter sido puladas ou visitadas "
                 "antes do início do log lido."),
        "rewards": field(
            [{"act": r.act, "kind": r.kind, "title": game_names.translate(r.title), "title_en": r.title,
              "area": place(r.area), "area_visited": r.area in visits, "how": game_names.translate(r.how),
              "options": [game_names.translate(o) for o in r.options], "warning": r.warning}
             for r in guide.rewards if r.act in acts] or None, Origin.IMPORTED,
            note="Recompensas permanentes e itens importantes do ato. O log não diz quais já foram obtidas; "
                 "area_visited só indica que a área foi visitada."),
        "visited_areas": field(seen or None, Origin.OBSERVED,
                               note="Áreas da campanha nos atos acima; a origem de cada uma está no item."),
        "guide": {"name": guide.name, "version": guide.version, "license": guide.license,
                  "acts_covered": guide.acts, "current_patch_compatibility": "unverified",
                  "names": game_names.info(),
                  "names_note": "Nomes de áreas, chefes, itens e NPCs trocados pelos do jogo em português; o texto "
                                "original da rota está em title_en."},
        "unavailable": ["completed_quests", "defeated_bosses", "collected_rewards"],
    }


def build_progress() -> dict:
    """Etapa da build que corresponde ao nível e ao ato do personagem, e o que muda na seguinte."""
    snap = Snapshot(with_history=True)
    state = snap.state()
    reached = find_reached(snap.timeline, state.name, state.name_configured)
    level = state.last_level and state.last_level.level
    level_origin = state.identity_origin(Origin.OBSERVED)
    act_origin = Origin.INFERRED if reached.act_confirmed else Origin.UNVERIFIED
    end_origin = Origin.INFERRED if reached.endgame_confirmed else Origin.UNVERIFIED
    out = {
        **snap.envelope(),
        "character": {
            "name": field(state.name, Origin.CONFIGURED if state.name_configured else
                          state.identity_origin(Origin.INFERRED)),
            "level": field(level, level_origin, state.last_level and state.last_level.occurred_at,
                           "Última subida de nível registrada neste computador."),
            "furthest_act": field(reached.act, act_origin, note="Ato mais avançado em que entrou, segundo o log."),
            "reached_endgame": field(reached.endgame or None, end_origin,
                                     note="Entrou em mapas ou na cidade do fim de jogo." if reached.endgame else
                                     "Nenhuma entrada em mapas ou na cidade do fim de jogo no log lido."),
        },
        "build": build_context(state.name),
        "unavailable": ["ascendancy", *UNAVAILABLE],
    }
    out["pob"] = pob_context(out["build"])

    def without_plan(note: str) -> dict:
        return {**out, **{key: field(None, Origin.UNAVAILABLE, note=note)
                          for key in ("plan", "current_stage", "next_stage", "stages")}}

    if out["build"]["value"] is None:
        return without_plan(out["build"]["note"])
    try:
        plan = load_plan()
    except BuildInvalid as exc:
        return without_plan(f"Etapas da build inválidas: {exc}.")
    if plan is None:
        return without_plan("Nenhuma etapa configurada para a build.")

    planned = Origin.IMPORTED if plan.imported else Origin.CONFIGURED

    def brief(index: int) -> dict:
        stage = plan.stages[index]
        return {"position": index + 1, "title": stage.title,
                "starts_at": {"level": stage.level, "act": stage.act, "endgame": stage.endgame}
                if stage.level or stage.act or stage.endgame else None}

    def content(stage: Stage) -> dict:
        return {"skills": [{"name": s.name, "supports": list(s.supports)} for s in stage.skills],
                "notables": list(stage.notables), "ascendancy": list(stage.ascendancy)}

    index = current_index(plan.stages, level, reached)
    following = 0 if index is None else index + 1
    # A escolha só é tão confiável quanto os dados que decidiram o início da etapa.
    used = [] if index is None else [plan.stages[index]]
    doubts = [origin for stage in used for needed, origin in (
        (stage.level, level_origin), (stage.act, end_origin if reached.endgame else act_origin),
        (stage.endgame, end_origin)) if needed]
    chosen = Origin.UNVERIFIED if Origin.UNVERIFIED in doubts else Origin.INFERRED
    out["plan"] = field({"name": plan.name, "imported_from": plan.imported}, planned,
                        note="Plano, não estado do personagem. A correspondência com o patch atual não foi verificada.")
    out["current_stage"] = field(
        None if index is None else {**brief(index), "recommended": {**content(plan.stages[index]),
                                                                    "origin": planned.value}}, chosen,
        note="Nenhuma etapa do plano começou, segundo o nível e o ato conhecidos." if index is None else
        "Etapa escolhida pelo nível e pelo ato. O log não diz se o personagem já usa o recomendado.")
    if following < len(plan.stages):
        stage = plan.stages[following]
        ahead = {**brief(following), "recommended_changes" if used else "recommended": {
            **(changes(used[0], stage) if used else content(stage)), "origin": planned.value}}
        note = ("Próxima etapa na ordem do plano." if brief(following)["starts_at"] else
                "Próxima na ordem do plano, sem início definido: quando adotá-la é escolha do jogador.")
        out["next_stage"] = field(ahead, chosen, note=note)
    else:
        out["next_stage"] = field(None, Origin.UNAVAILABLE, note="A etapa atual é a última do plano.")
    out["stages"] = field([brief(i) for i in range(len(plan.stages))], planned)
    return out
