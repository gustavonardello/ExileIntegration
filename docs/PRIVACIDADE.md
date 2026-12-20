# Privacidade

## O que é lido

- O log do jogo (`Client.txt`), só para leitura. Chat, IPs e nomes de outros jogadores são descartados.
- Arquivos da Steam que dizem onde o jogo está instalado e qual é o build.
- A build que você configura ou importa, as builds que o aplicativo Guia do Exilado salvou neste computador, para você escolher uma, e os itens que você importa do Path of Building 2 ou cola do jogo. A área de transferência nunca é lida sozinha.

O programa não lê a memória do jogo, não envia comandos a ele e não altera seus arquivos.

## O que vai para a internet

**Quando você usa um cliente de IA, as respostas das ferramentas vão para o provedor dessa IA**, como a Anthropic ou a OpenAI. Elas podem ter nome, classe e nível do personagem, áreas visitadas, mortes, horários de sessão, a build e seus nomes, e os itens importados ou colados. Valem as regras de privacidade desse provedor.

O ExileIntegration em si só acessa a rede em dois casos, sempre no GitHub: para baixar o POE2-MCP, na instalação ou pelo botão em Configurações, e quando você roda `data_sources atualizar guia`, que baixa a rota.

## O que fica guardado no computador

| Onde | O quê |
|---|---|
| `config/` | Build e cópias anteriores, itens equipados importados e os 20 últimos itens colados |
| `data/history.db` | Histórico do personagem, só se você ligar. Dá para apagar ou desligar na janela |
| `data/logs`, ou `%LOCALAPPDATA%\ExileIntegration\logs` ao usar a partir do código | Diagnóstico do POE2-MCP: os últimos 8 arquivos, com caminhos e segredos filtrados |

## Como parar

Remova o cadastro em Clientes de IA. Para apagar os dados, desligue o histórico e apague `config/`.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.
