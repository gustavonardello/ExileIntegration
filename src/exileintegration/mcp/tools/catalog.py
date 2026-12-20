"""Ferramentas de catálogo: habilidades (via POE2-MCP), suportes, itens, passivas e ascendências."""
import asyncio
import re

from exileintegration.catalog.details import (INTERNAL, MAX_NAME, ascendancies, items, key, lookup, parts,
                                              passives, supports, verdict)
from exileintegration.events.model import Origin


def register_skill(mcp, backend):
    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_skill_details(skill: str) -> dict:
        """Consulta habilidade no catálogo POE2-MCP por nome ou identificador curto."""
        if not isinstance(skill, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9 _'-]{0,79}", skill):
            return {"status": "invalid_input", "error": "habilidade inválida"}
        try:
            result = await backend.call("inspect_spell_gem", {"spell_name": skill.strip()})
            if not result or result.lstrip().lower().startswith(("error:", "spell not found", "gem not found")) or "not found in data/" in result.lower():
                return {"status": "not_found", "skill": skill}
            return {"status": "ok", "skill": skill, "source": "POE2-MCP inspect_spell_gem",
                    "current_patch_compatibility": "unverified", "details": result}
        except ValueError:
            return {"status": "not_found", "skill": skill}
        except (RuntimeError, TimeoutError, OSError) as exc:
            return {"status": "unavailable", "skill": skill, "error": type(exc).__name__}


def register(mcp, backend):
    """Expõe as quatro ferramentas. Exige INTERNAL na lista de ferramentas internas permitidas."""

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_support_details(support: str, skill: str | None = None) -> dict:
        """Gema de suporte do catálogo local, pelo nome em inglês: tipos exigidos, custo e efeitos.
        Com skill, diz também se o suporte funciona com essa habilidade.

        raw_effects usa os identificadores internos do jogo. É catálogo, não o que o personagem tem.
        """
        if skill is not None and (not isinstance(skill, str) or len(skill) > MAX_NAME or not key(skill)
                                  or not skill.isprintable()):
            return {"status": "invalid_input", "error": "habilidade inválida"}
        out = await asyncio.to_thread(lookup, supports, support)
        if skill is None or out["status"] != "ok":
            return out
        # Um grupo com duas habilidades, como "Blasphemy + Temporal Chains", vale se servir a uma delas.
        skills = [part.strip() for part in skill.split(" + ")]
        try:
            granted = await asyncio.to_thread(parts)
            effects = [effect for name in skills for effect in granted.get(key(name), [])]
            ask = lambda names: backend.call(INTERNAL, {"support_gems": [out["matches"][0]["name"]],
                                                        "active_skills": names})
            text = await ask(skills + effects)
            # O validador não conhece algumas habilidades concedidas, como os comandos dos esqueletos.
            skipped = [e for e in effects if f"Unknown active skill '{e}'" in text]
            if skipped:
                text = await ask(skills + [e for e in effects if e not in skipped])
            works = verdict(text)
            if skipped and works["value"] is False:
                works = {"value": None, "origin": Origin.UNAVAILABLE.value, "reasons": works["reasons"],
                         "note": "Não serve à habilidade principal, e parte das que a gema concede não pôde ser avaliada."}
        except (RuntimeError, ValueError, KeyError, TypeError, TimeoutError, OSError) as exc:
            works = {"value": None, "origin": Origin.UNAVAILABLE.value, "error": type(exc).__name__}
        return {**out, "works_with_skill": {"skill": skill, **works}}

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_item_details(item: str) -> dict:
        """Item único ou base de item do catálogo local, pelo nome em inglês.

        É catálogo: não diz o que o personagem tem, nem preço, nem se o item pode ser obtido hoje.
        """
        return await asyncio.to_thread(lookup, items, item)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_passive_details(passive: str) -> dict:
        """Passiva notável, keystone ou nó de ascendência do catálogo local, pelo nome em inglês.

        Nomes repetidos trazem todos os nós em matches. É catálogo: não diz o que o personagem alocou.
        """
        return await asyncio.to_thread(lookup, passives, passive)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_ascendancy_details(ascendancy: str) -> dict:
        """Ascendência do catálogo local, pelo nome em inglês: classe e todos os nós com seus efeitos.

        É catálogo: não diz qual ascendência o personagem escolheu.
        """
        return await asyncio.to_thread(lookup, ascendancies, ascendancy)
