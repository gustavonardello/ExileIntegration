# Changelog

## 0.2.0-beta.2 — beta, pré-lançamento (20/12/2026)

- Tela Build: botão para importar uma build salva pelo aplicativo Guia do Exilado, sem código e sem comando. Serve para as da Mobalytics. Só lê o arquivo local; o plano anterior fica numa cópia.
- Painel: sem build, aparece um aviso só, com atalho para a tela Build, em vez do mesmo aviso em cada linha.
- Continuam 12 ferramentas, todas só leitura.

## 0.2.0-beta.1 — beta, pré-lançamento (20/12/2026)

Primeira beta. Mesmas 12 ferramentas, todas só leitura. Quem tem a 0.1.0 pode instalar por cima: a build, os itens e o histórico ficam.

### Etapa 23 — versão beta (20/12/2026)

- Versões de teste levam o sufixo `-beta.N`. No arquivo do instalador, o Windows mostra também a parte numérica.
- Continuam valendo as limitações do README: instalador testado em um só computador, sem assinatura digital e sem conferir o WebView2.

### Revisão do layout da janela (20/12/2026)

- Selos de origem numa coluna à direita, espaçamento único, blocos de situação iguais no Painel e cartões em uma coluna com a janela estreita.
- Nível, datas, classe e situação do catálogo aparecem do mesmo jeito em todas as telas. "Indisponível" não se repete mais.
- Personagem: eventos logo após a sessão, numa lista com rolagem, e itens em colunas. Configurações: título, log do jogo junto do histórico e privacidade por último.
- O total do histórico no Painel já inclui os eventos da leitura atual; antes podia ficar uma leitura atrás.

## 0.1.0 — pré-lançamento (19/12/2026)

### Etapa 20 — instalador Windows (19/12/2026)

- Instalador para o usuário atual, sem administrador, com Python e pacotes próprios, separados de outros Pythons da máquina. O POE2-MCP é baixado à parte, num commit fixo, e conferido arquivo por arquivo.
- Claude Desktop em "Clientes de IA" e em `python -m exileintegration.clients`. O instalador oferece a conexão numa caixa já marcada, e há um pacote `.mcpb` como alternativa.
- O desinstalador remove só os cadastros desta instalação e pergunta antes de apagar a build e o histórico.
- Botão para baixar o catálogo em Configurações, e comando `python -m exileintegration.integrations.poe2_mcp.download`.
- Importar uma build funciona mesmo quando a pasta `config/` ainda não existe.
- Continuam 12 ferramentas, todas só leitura.

### Itens do personagem (19/12/2026)

- Nova ferramenta só leitura `get_character_items` (agora são 12): itens equipados, importados do código do Path of Building 2, e itens copiados no jogo com Ctrl+C e colados na janela.
- Cartões "Itens equipados" e "Itens para comparar" na tela Personagem. A build planejada não muda ao importar itens.
- Não é em tempo real, e o inventário e o baú não são lidos: a API da GGG não os oferece para o PoE2.

### Etapa 19 — segurança e licenças (19/12/2026)

- Licença MIT. O POE2-MCP (AGPL-3.0) é baixado à parte, num commit fixado e conferido por hashes, que agora ignoram a quebra de linha do Windows.
- Nomes extraídos do jogo e o extrator ficam fora da publicação. Sem eles, áreas não visitadas não têm nome em português e a rota mantém os nomes em inglês.
- Avisos de privacidade e de não afiliação à Grinding Gear Games no README e na interface.
- O transporte padrão passa a ser stdio; HTTP exige `--transport streamable-http`. No HTTP, conexões WebSocket são recusadas.
- O filtro de saída cobre caminhos com espaço ou `/` e valores de token. A descrição de `get_campaign_progress` informa os Atos 1 a 6.
- `scripts/check_publication.py` lista o que seria publicado e falha se houver dado pessoal, segredo ou arquivo que não deve sair.
- Continuam 11 ferramentas, todas só leitura.

### Etapa 18 — bases de dados (19/12/2026)

- `python -m exileintegration.data_sources` mostra origem, versão e situação de cada base, confere o catálogo com o jogo instalado e atualiza a rota e os nomes, com prévia, cópia da base anterior e restauração.
- A campanha agora cobre os Atos 5 e 6. Nomes extraídos de novo do build 27491293 da Steam.
- `get_game_data_version` ganhou `installed_game` e `sources`; os campos anteriores não mudaram. Continuam 11 ferramentas, todas só leitura.
- Cartão "Bases de dados" em Configurações.
- O catálogo aparece como desatualizado em relação ao jogo instalado; a cópia do POE2-MCP não foi trocada.

### Etapa 17 — dependências (19/12/2026)

- `requirements/windows-py313.txt` fixa 59 pacotes com hashes; `anyio`, `pydantic` e `uvicorn` passam a ser declarados no `pyproject.toml`.
- `python -m exileintegration.diagnostics.environment` confere Python, pacotes, WebView2 e a cópia do POE2-MCP, sem mudar nada.
- A cópia do POE2-MCP ganhou `LICENSE`, `NOTICE` e um manifesto de hashes; `THIRD_PARTY_NOTICES.md` lista todos os pacotes.
- A `.venv` em uso passou para essa lista; 33 pacotes saíram.
- Sem mudança nas 11 ferramentas MCP.

### Etapa 16 — configuração assistida dos clientes de IA (19/12/2026)

- Cartão "Clientes de IA" em Configurações e comando `python -m exileintegration.clients`, para cadastrar, testar e remover o Gateway no Claude Code e no Codex CLI sem editar arquivos.
- A mudança é mostrada antes de gravar. Em falha, o cadastro anterior é refeito; o `config.toml` do Codex ganha uma cópia.
- No Claude Code, o cadastro passa a valer em qualquer pasta (escopo de usuário).
- Sem dependência nova e sem mudança nas 11 ferramentas MCP.

### Etapa 15 — interface gráfica Windows (18/12/2026)

- `python -m exileintegration.desktop` abre uma janela com Painel, Personagem, Build e Configurações, atualizada a cada 2 segundos.
- Cada dado mostra sua origem (observado, configurado, importado, inferido, não verificado, indisponível).
- Configurações editam `config/build.json` e o histórico local; a tela Build importa um código do Path of Building. Toda gravação guarda uma cópia do arquivo anterior.
- Nova dependência opcional `pywebview==6.2.1` (extra `desktop`), que usa o WebView2 do Windows. O Gateway segue dependendo só de `mcp`.
- Sem mudança nas 11 ferramentas MCP.

### Etapa 14 — estrutura definitiva (18/12/2026)

- Código da POC (`poc/chatgpt-gateway`) reorganizado no pacote `src/exileintegration`, por área.
- `server.py` dividido em servidor, transporte HTTP, sessão do POE2-MCP, logs de diagnóstico e ferramentas.
- Caminhos de dados centralizados em `exileintegration.configuration.paths`.
- Suítes em `tests/unit` e `tests/integration`, com `tests/run_all.py`.
- Geradores de dados em `scripts/`; importadores de build viram `python -m exileintegration.builds.import_pob` e `import_build`.
- `poc/chatgpt-gateway/server.py` vira repasse para o pacote, para os cadastros antigos seguirem funcionando.
- Sem mudança de comportamento: as 11 ferramentas, seus nomes, descrições e esquemas são os mesmos.

### MVP (17/12/2026)

- Gateway MCP somente leitura com 11 ferramentas, log do jogo em PT-BR, campanha (Atos 1 a 4), builds, catálogo, histórico local, nomes do jogo e Path of Building.
