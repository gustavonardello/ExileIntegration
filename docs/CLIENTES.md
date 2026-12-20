# Clientes de IA

## Pela janela ou por comando

Na janela, use Configurações, Clientes de IA. Por comando, sem `--aplicar` nada é gravado:

```powershell
.\.venv\Scripts\python.exe -m exileintegration.clients status
.\.venv\Scripts\python.exe -m exileintegration.clients configurar
.\.venv\Scripts\python.exe -m exileintegration.clients configurar --aplicar
.\.venv\Scripts\python.exe -m exileintegration.clients testar
.\.venv\Scripts\python.exe -m exileintegration.clients remover --aplicar
```

Um nome no fim (`claude-desktop`, `claude` ou `codex`) limita a ação ao Claude Desktop, ao Claude Code ou ao Codex CLI. Só a entrada `exileintegration` é alterada. No programa instalado, troque `.\.venv\Scripts\python.exe` por `.\python\python.exe`.

## Claude Desktop

Ele regrava a própria configuração enquanto está aberto. Para cadastrar ou remover, feche-o por completo (ícone perto do relógio, Sair). O arquivo anterior ganha uma cópia ao lado.

A configuração fica em `%LOCALAPPDATA%\Claude-Data\claude_<código>\claude_desktop_config.json` nas versões atuais; as antigas usavam `%APPDATA%\Claude`. O programa procura a pasta certa.

A alternativa é a extensão: gere o `ExileIntegration.mcpb` em Configurações, Clientes de IA, e abra-o no Claude Desktop, em Configurações, Extensões. Use só um dos dois, para as ferramentas não aparecerem em dobro.

## À mão

Troque `C:\CAMINHO\ExileIntegration` pela pasta do projeto.

Claude Code:

```powershell
claude.cmd mcp add --scope user --transport stdio exileintegration -- 'C:\CAMINHO\ExileIntegration\.venv\Scripts\python.exe' -m exileintegration --transport stdio
```

Codex CLI, em `%USERPROFILE%\.codex\config.toml`:

```toml
[mcp_servers.exileintegration]
command = 'C:\CAMINHO\ExileIntegration\.venv\Scripts\python.exe'
args = ['-m', 'exileintegration', '--transport', 'stdio']
startup_timeout_sec = 20
tool_timeout_sec = 120
```

Outros clientes MCP: escolha STDIO, com o mesmo comando e os mesmos argumentos. Nenhuma variável de ambiente, porta ou senha é necessária. O Claude Desktop, o Claude Code e o Codex CLI foram testados; os demais, não.

## Se as ferramentas não aparecerem

Reinicie o cliente e espere uns 10 segundos antes do primeiro pedido: o Gateway leva alguns segundos para conectar. A primeira consulta ao catálogo pode levar mais tempo.

## HTTP local

`--transport streamable-http` atende só em `127.0.0.1` e exige a variável `EXILE_GATEWAY_TOKEN`, com 32 caracteres aleatórios ou mais, enviada como `Authorization: Bearer`. Não exponha essa porta por túnel ou proxy.
