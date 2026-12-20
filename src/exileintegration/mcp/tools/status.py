"""Ferramentas de estado do Gateway e versão dos dados."""
import json
from datetime import datetime, timezone

from exileintegration import __version__
from exileintegration.data_sources import registry
from exileintegration.integrations.poe2_mcp import backend as poe2


def register(mcp, backend):
    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_integration_status() -> dict:
        """Estado do gateway local e da sessão interna; não inicia o POE2-MCP."""
        return {"service": "ExileIntegration", "version": __version__, "status": "running",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "poe2_mcp_available": poe2.RUNTIME.is_dir() and poe2.VERSION.is_file(),
                "poe2_mcp_session_active": backend.active,
                "internal_transport": "stdio"}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_game_data_version() -> dict:
        """Revisão do catálogo, build do jogo instalado e situação de cada base de dados.

        O build vem da Steam; o número do patch instalado não é conhecido.
        """
        bases = registry.report()
        try:
            proof = await backend.call("inspect_spell_gem", {"spell_name": "Essence Drain"})
            manifest = json.loads(poe2.VERSION.read_text(encoding="utf-8"))
            revision = manifest.get("released_as")
            if not revision or revision not in proof:
                raise ValueError("revisão do manifesto não confirmada na resposta MCP")
            return {"declared_patch": manifest.get("patch_version"), "revision": revision,
                    "source": "POE2-MCP inspect_spell_gem + manifesto local data/game/version.json",
                    "extracted_at": manifest.get("extracted_at"),
                    "update_limitations": "Snapshot local; atualizações e hotfixes não verificados.",
                    "current_patch_compatibility": "unverified", **bases}
        except (RuntimeError, ValueError, TimeoutError, OSError) as exc:
            return {"status": "unavailable", "error": type(exc).__name__,
                    "current_patch_compatibility": "unverified", **bases}
