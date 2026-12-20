# ExileIntegration

Gateway MCP local e **somente leitura** que dá a assistentes de IA (Claude Code, Codex CLI e outros clientes MCP) o contexto do seu personagem no Path of Exile 2: nível, área, campanha, build planejada, histórico e um catálogo de habilidades, suportes, itens e passivas.

Os dados vêm do log local do jogo (`Client.txt`), dos arquivos da build que você importa e de uma cópia isolada do POE2-MCP. Nada é escrito no jogo. O programa só acessa a internet para baixar o POE2-MCP, na instalação, e quando você pede para atualizar a rota da campanha. Cada dado informa sua origem (`origin`), para a IA não confundir o plano com o que o personagem realmente tem.

**Privacidade:** ao usar um cliente de IA, o contexto do personagem vai para o provedor dessa IA. Veja [docs/PRIVACIDADE.md](docs/PRIVACIDADE.md).

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Baixar

**Versão beta (0.2.0-beta.2, pré-lançamento).** Pode ter falhas, e algo ainda pode mudar até a versão estável. O instalador para Windows 10 e 11 de 64 bits está em [Releases](https://github.com/gustavonardello/ExileIntegration/releases). O passo a passo está em [docs/INSTALACAO.md](docs/INSTALACAO.md).

Limitações conhecidas:

- O instalador só foi testado em um computador.
- Ele não tem assinatura digital, então o Windows pode avisar que o editor é desconhecido. O hash SHA-256 está na página da versão.
- Ele não verifica se o Microsoft Edge WebView2 Runtime está instalado. Sem ele, a janela não abre.
- O programa só foi usado com o jogo em português do Brasil.
- Áreas ainda não visitadas ficam sem nome em português.

## Estrutura

```
src/exileintegration/   o pacote (python -m exileintegration)
  mcp/                  servidor, transportes e as 12 ferramentas
  integrations/         log do jogo e sessão com o POE2-MCP
  events/ character/ campaign/ builds/ items/ catalog/ persistence/
  configuration/        pastas usadas (config/, data/, evidence/, runtime do POE2-MCP)
  diagnostics/          logs do processo filho e verificação do ambiente
  desktop/              interface gráfica (python -m exileintegration.desktop)
  data_sources/         origem, versão e atualização das bases (python -m exileintegration.data_sources)
  clients/              cadastro nos clientes de IA (python -m exileintegration.clients)
tests/                  unit/, integration/ e run_all.py
requirements/           versões exatas dos pacotes, com hashes
scripts/                geradores de dados e do instalador, e verificador de publicação
installer/              script do instalador Windows (Inno Setup)
config/ data/           sua build e o histórico local (não versionados)
docs/                   guias de uso
poc/poe2-mcp/runtime    cópia do POE2-MCP, baixada à parte (não versionada)
```

## Como rodar (Windows, PowerShell, a partir desta pasta)

Há um instalador e a instalação a partir do código: siga [docs/INSTALACAO.md](docs/INSTALACAO.md). Para conferir o ambiente, sem mudar nada:

```powershell
.\.venv\Scripts\python.exe -m exileintegration.diagnostics.environment
```

Cadastro no Claude Desktop, no Claude Code e no Codex CLI, pela tela Configurações da interface gráfica ou por comando. Sem `--aplicar`, o comando só mostra o que mudaria:

```powershell
.\.venv\Scripts\python.exe -m exileintegration.clients configurar --aplicar
```

Abrir a interface gráfica (Painel, Personagem, Build e Configurações; requer o pywebview, já incluído na lista de pacotes):

```powershell
.\.venv\Scripts\python.exe -m exileintegration.desktop
```

Importar uma build do Path of Building ou do Guia do Exilado, pela tela Build ou por comando:

```powershell
.\.venv\Scripts\python.exe -m exileintegration.builds.import_pob codigo.txt --nome "Minha build"
.\.venv\Scripts\python.exe -m exileintegration.builds.import_build ARQUIVO_DO_GUIA.json
```

Ver a origem de cada base e se ela corresponde ao jogo instalado (`atualizar guia` busca a rota mais nova):

```powershell
.\.venv\Scripts\python.exe -m exileintegration.data_sources status
```

Rodar as suítes de regressão:

```powershell
.\.venv\Scripts\python.exe tests\run_all.py
```

Antes de publicar, conferir que nada pessoal, secreto ou de terceiros vai junto:

```powershell
.\.venv\Scripts\python.exe scripts\check_publication.py
```

## Licença

MIT; ver [LICENSE](LICENSE). Componentes de terceiros têm licenças próprias, e os nomes do jogo pertencem à Grinding Gear Games: ver [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). O POE2-MCP é AGPL-3.0 e não vem junto.
