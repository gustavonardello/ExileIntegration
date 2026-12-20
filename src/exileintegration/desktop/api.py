"""Ponte entre a janela e o núcleo: a única lista de funções que o JavaScript pode chamar.

Os métodos públicos de Api viram window.pywebview.api.<nome>() na página. Cada um devolve um dict
serializável em JSON e nunca levanta exceção: um erro vira {"status": "error", "error": "..."}.
Leitura do jogo só pelo núcleo (Client.txt, nunca gravado). Gravações só nos arquivos do usuário,
sempre a pedido de um botão, com cópia do arquivo anterior.
"""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from exileintegration import __version__
from exileintegration.builds import config as build_config
from exileintegration.builds import import_build, plan, pob
from exileintegration.clients import extension
from exileintegration.clients import setup as clients
from exileintegration.configuration import paths
from exileintegration.data_sources import registry
from exileintegration.diagnostics import environment
from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.integrations.poe2_mcp import download
from exileintegration.items import store as items
from exileintegration.persistence import history

EVENT_TYPES = ("all", "area", "level", "death", "session")
MAX_EVENTS = 100
MAX_POB_TEXT = 2_000_000


def _safe(reader, *args) -> dict:
    try:
        return reader(*args)
    except game_log.LogUnavailable as exc:
        return {"status": "unavailable", "error": str(exc)}
    except Exception as exc:  # A janela segue aberta mesmo com um erro inesperado do núcleo.
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}


def backup(path: Path) -> Path | None:
    """Copia o arquivo para <nome>.bak-AAAAMMDD-HHMMSS ao lado dele antes de uma gravação."""
    if not path.is_file():
        return None
    copy = path.with_name(f"{path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
    shutil.copy2(path, copy)
    return copy


def data_version() -> dict:
    """Revisão declarada no manifesto local do POE2-MCP, sem iniciar o POE2-MCP."""
    try:
        manifest = json.loads(paths.POE2_VERSION.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"status": "unavailable", "error": type(exc).__name__, "current_patch_compatibility": "unverified"}
    return {"status": "ok", "declared_patch": manifest.get("patch_version"), "revision": manifest.get("released_as"),
            "extracted_at": manifest.get("extracted_at"), "source": "manifesto local data/game/version.json",
            "current_patch_compatibility": "unverified", "state": registry.catalog(registry.installed_game())["state"]}


def log_info() -> dict:
    try:
        path = game_log.find_log()
        size = path.stat().st_size
    except game_log.LogUnavailable as exc:
        return {"found": False, "path": None, "error": str(exc)}
    except OSError:
        return {"found": False, "path": str(path), "error": "Client.txt não pôde ser lido"}
    return {"found": True, "path": str(path), "bytes": size}


def history_info() -> dict:
    if history.history_path() is None:
        return {"enabled": False, "available": False,
                "note": "Com EXILE_CLIENT_LOG definido, o histórico precisa de EXILE_HISTORY."}
    if not history.enabled():
        return {"enabled": False, "available": True, "path": str(history.history_path())}
    try:
        return {"enabled": True, "available": True, "path": str(history.history_path()), **history.status()}
    except Exception as exc:
        return {"enabled": True, "available": True, "error": f"{type(exc).__name__}: {exc}"}


class Api:
    """Funções chamadas pela página. Só métodos públicos são expostos."""

    def overview(self) -> dict:
        """Tudo que o Painel, o Personagem e a Build mostram, numa leitura só do log."""
        read = {"character": _safe(game_log.character_context),
                "campaign": _safe(game_log.campaign_progress),
                "build": _safe(game_log.build_progress)}
        # O histórico vem por último: a leitura acima pode acrescentar eventos a ele.
        return {"version": __version__, "log": log_info(), "data": data_version(), **read, "history": history_info()}

    def events(self, event_type: str = "all", limit: int = 30) -> dict:
        if event_type not in EVENT_TYPES:
            return {"status": "error", "error": "tipo de evento desconhecido"}
        try:
            limit = max(1, min(MAX_EVENTS, int(limit)))
        except (TypeError, ValueError):
            return {"status": "error", "error": "limite inválido"}
        return _safe(game_log.recent_events, event_type, limit)

    def settings(self) -> dict:
        path = build_config.build_path()
        try:
            raw = build_config.read_json(path, build_config.MAX_BYTES)
            build = {"status": "ok", "value": raw}
        except FileNotFoundError:
            build = {"status": "missing", "value": None}
        except build_config.BuildInvalid as exc:
            build = {"status": "invalid", "error": str(exc), "value": None}
        pob_path = path.with_name(pob.FILE)
        return {"build_file": str(path), "build": build, "pob_file": str(pob_path), "pob_exists": pob_path.is_file(),
                "log": log_info(), "history": history_info()}

    def save_build(self, data: dict) -> dict:
        """Grava config/build.json com os campos conhecidos, validados como o Gateway valida ao ler."""
        if not isinstance(data, dict):
            return {"status": "error", "error": "dados inválidos"}
        clean = {}
        try:
            for key in build_config.TEXTS:
                value = (data.get(key) or "").strip() if isinstance(data.get(key), str) else data.get(key)
                if key == "name" or value:
                    clean[key] = build_config._text(value, key)
            skills = data.get("main_skills") or []
            if isinstance(skills, str):
                skills = [s.strip() for s in skills.split(",")]
            if not isinstance(skills, list):
                raise build_config.BuildInvalid("main_skills precisa ser uma lista")
            skills = [s.strip() for s in skills if isinstance(s, str) and s.strip()]
            if len(skills) > build_config.MAX_SKILLS:
                raise build_config.BuildInvalid(f"no máximo {build_config.MAX_SKILLS} habilidades principais")
            clean["main_skills"] = [build_config._text(s, "main_skills") for s in skills]
        except build_config.BuildInvalid as exc:
            return {"status": "error", "error": str(exc)}
        path = build_config.build_path()
        try:
            copy = backup(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            build_config.load_build()  # Confere que o Gateway aceita o que foi gravado.
        except build_config.BuildInvalid as exc:
            if copy:
                shutil.copy2(copy, path)
            return {"status": "error", "error": f"arquivo gravado foi recusado e o anterior voltou: {exc}"}
        except OSError as exc:
            return {"status": "error", "error": f"não foi possível gravar: {exc}"}
        return {"status": "ok", "path": str(path), "backup": str(copy) if copy else None}

    def import_pob(self, text: str, name: str = "", replace: bool = False) -> dict:
        """Mesmo caminho de python -m exileintegration.builds.import_pob, a partir do texto colado."""
        if not isinstance(text, str) or not text.strip():
            return {"status": "error", "error": "cole o código de exportação ou o XML do Path of Building"}
        if len(text) > MAX_POB_TEXT:
            return {"status": "error", "error": "texto grande demais"}
        out = build_config.build_path().with_name(pob.FILE)
        if out.exists() and not replace:
            return {"status": "exists", "error": f"{pob.FILE} já existe; marque substituir para trocá-lo"}
        imported = {"source": "Path of Building 2", "at": datetime.now().astimezone().isoformat(timespec="seconds")}
        if isinstance(name, str) and name.strip():
            imported["name"] = name.strip()[:120]
        try:
            plan = pob.convert(text.strip(), pob.load_tree(), imported)
        except pob.PobInvalid as exc:
            return {"status": "error", "error": f"build não importada: {exc}"}
        except Exception as exc:
            return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        try:
            copy = backup(out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        except OSError as exc:
            return {"status": "error", "error": f"não foi possível gravar: {exc}"}
        meta = plan["meta"]
        return {"status": "ok", "name": plan["name"], "class": meta.get("class"), "ascendancy": meta.get("ascendancy"),
                "skill_sets": len(plan["skill_sets"]), "trees": len(plan["trees"]),
                "unknown_nodes": sum(t["unknown_nodes"] for t in plan["trees"]),
                "backup": str(copy) if copy else None}

    def guide_builds(self) -> dict:
        """Builds salvas pelo Guia do Exilado neste computador, e se já existe um plano importado."""
        return _safe(lambda: {
            "status": "ok", "plan_exists": build_config.build_path().with_name(plan.FILE).is_file(),
            "builds": [{"id": key, "name": str(b["name"]), "stages": len(b["stages"]),
                        "at": datetime.fromtimestamp(b["importedAt"] / 1000, timezone.utc).isoformat(timespec="seconds"),
                        "source": str((b.get("source") or {}).get("kind") or "?")}
                       for key, b in import_build.saved().items()]})

    def import_guide(self, build_id: str, replace: bool = False) -> dict:
        """Grava o plano de uma build da lista acima. O id só vale se estiver na lista: não é um caminho."""
        build = import_build.saved().get(build_id) if isinstance(build_id, str) else None
        if build is None:
            return {"status": "error", "error": "build não encontrada no Guia do Exilado"}
        out = build_config.build_path().with_name(plan.FILE)
        try:
            data, unknown = import_build.load(build)
            text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
            done = {"status": "ok", "name": data["name"], "stages": len(data["stages"]), "unknown_nodes": unknown}
            if out.is_file() and self._same_plan(out, data):
                return {**done, "unchanged": True, "backup": None}
            if out.exists() and not replace:
                return {"status": "exists", "error": "já existe um plano importado; confirme para trocá-lo"}
            copy = backup(out)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
        except build_config.BuildInvalid as exc:
            return {"status": "error", "error": f"build não importada: {exc}"}
        except OSError as exc:
            return {"status": "error", "error": f"não foi possível gravar: {exc}"}
        return {**done, "unchanged": False, "backup": str(copy) if copy else None}

    @staticmethod
    def _same_plan(path: Path, data: dict) -> bool:
        """Igual em tudo menos na data da importação."""
        try:
            old = json.loads(path.read_text(encoding="utf-8-sig"))
            return {**old, "imported": {**old["imported"], "at": None}} == {**data, "imported": {**data["imported"], "at": None}}
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def items(self) -> dict:
        """Itens equipados importados e itens colados, como a ferramenta get_character_items devolve."""
        return _safe(items.character_items)

    def import_equipment(self, text: str) -> dict:
        """Grava os itens do código do Path of Building 2. Não mexe na build planejada."""
        if not isinstance(text, str) or not text.strip():
            return {"status": "error", "error": "cole o código de exportação do Path of Building 2"}
        if len(text) > MAX_POB_TEXT:
            return {"status": "error", "error": "texto grande demais"}
        try:
            saved = items.save_equipment(text.strip())
        except (pob.PobInvalid, OSError) as exc:
            return {"status": "error", "error": f"itens não importados: {exc}"}
        return {"status": "ok", "count": len(saved["items"]), "imported_from_account": saved["imported_from_account"],
                **saved["character"]}

    def add_item(self, text: str) -> dict:
        """Guarda um item copiado no jogo e colado pelo usuário. A janela não lê a área de transferência."""
        try:
            return {"status": "ok", "name": items.add_pasted(text)["name"]}
        except (items.ItemInvalid, build_config.BuildInvalid, OSError) as exc:
            return {"status": "error", "error": str(exc)}

    def remove_item(self, item_id: str) -> dict:
        try:
            return {"status": "ok"} if items.remove_pasted(item_id) else {"status": "error", "error": "item não encontrado"}
        except (build_config.BuildInvalid, OSError) as exc:
            return {"status": "error", "error": str(exc)}

    def data_sources(self) -> dict:
        """Origem, versão e situação de cada base; a atualização é só por comando."""
        return _safe(lambda: {"status": "ok", **registry.report()})

    def poe2_status(self) -> dict:
        """Se a cópia do POE2-MCP está presente e íntegra."""
        return _safe(lambda: {"status": "ok", "check": environment.check_poe2()})

    def poe2_download(self) -> dict:
        """Baixa do GitHub a cópia fixada do POE2-MCP. Só a pedido do botão; é o único acesso à rede da janela."""
        return _safe(download.install)

    def extension_build(self) -> dict:
        """Grava o pacote .mcpb, para quem prefere instalar como extensão do Claude Desktop."""
        return _safe(lambda: {"status": "ok", "path": str(extension.build(paths.ROOT / extension.FILE))})

    def clients_status(self) -> dict:
        """Estado do cadastro em cada cliente de IA, só da entrada exileintegration."""
        return _safe(lambda: {"status": "ok", "clients": [clients.status(c) for c in clients.CLIENTS],
                              "manual": {"command": str(clients.python_path()), "args": clients.ARGS}})

    def client_plan(self, client: str, action: str) -> dict:
        """O que a ação mudaria, para a janela mostrar antes de pedir a confirmação."""
        return _safe(clients.plan, client, action)

    def client_apply(self, client: str, action: str) -> dict:
        return _safe(clients.apply, client, action)

    def client_test(self, client: str) -> dict:
        return _safe(clients.test, client)

    def history_on(self, months: int | None = None) -> dict:
        if history.history_path() is None:
            return {"status": "error", "error": "histórico indisponível com EXILE_CLIENT_LOG sem EXILE_HISTORY"}
        try:
            months = int(months) if months else None
            if months is not None and not 1 <= months <= history.MAX_MONTHS:
                return {"status": "error", "error": f"retenção de 1 a {history.MAX_MONTHS} meses"}
            history.turn_on(months)
            try:
                game_log.monitor.poll()  # Importa o log atual, como "history ligar".
            except game_log.LogUnavailable:
                pass
        except Exception as exc:
            return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        return {"status": "ok", "history": history_info()}

    def history_erase(self) -> dict:
        try:
            if history.enabled():
                history.erase()
        except Exception as exc:
            return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        return {"status": "ok", "history": history_info()}

    def history_off(self) -> dict:
        try:
            if history.history_path() is not None:
                history.turn_off()
        except Exception as exc:
            return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        return {"status": "ok", "history": history_info()}
