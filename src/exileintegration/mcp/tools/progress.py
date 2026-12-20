"""Ferramentas de progresso: campanha e build planejada."""
from exileintegration.integrations.game_logs import client_log as game_log
from exileintegration.mcp.tools.common import read_game_log


def register(mcp):
    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_campaign_progress() -> dict:
        """Progresso da campanha: ato e posição na rota deduzidos das áreas visitadas no log local,
        próximos objetivos e recompensas do ato segundo um guia importado, que cobre os atos 1 a 6.

        O log não registra missões, chefes derrotados nem recompensas obtidas: não os trate como concluídos.
        """
        return await read_game_log(game_log.campaign_progress)

    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_build_progress() -> dict:
        """Etapa da build planejada que corresponde ao nível e ao ato do personagem no log local, com habilidades,
        suportes e passivas recomendados, e o que muda na etapa seguinte.

        É o plano, não o que o personagem usa: o log não informa gemas equipadas, passivas nem ascendência.
        """
        return await read_game_log(game_log.build_progress)
