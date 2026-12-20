# Instalação no Windows

## Pelo instalador

Requer Windows 10 ou 11 de 64 bits. Não pede administrador, Python nem Git, e não muda o PATH.

1. Feche o Claude Desktop por completo, se for conectá-lo: ícone perto do relógio, Sair.
2. Abra `ExileIntegration-<versão>-instalador.exe`. Ele não tem assinatura digital, então o Windows pode avisar que o editor é desconhecido.
3. Deixe marcada "Conectar ao Claude Desktop", se quiser. Os outros clientes se cadastram depois, em Configurações.
4. O instalador baixa do GitHub o [POE2-MCP](https://github.com/HivemindOverlord/poe2-mcp), um programa separado sob AGPL-3.0, e confere cada arquivo. Se falhar, use o botão em Configurações, Bases de dados.

Tudo fica em `%USERPROFILE%\ExileIntegration`, e há um atalho no menu Iniciar. Para atualizar, feche a janela e os clientes de IA e rode o instalador novo: a build e o histórico ficam.

Para desinstalar, use Aplicativos instalados, no Windows. O desinstalador remove os cadastros que apontam para esta instalação e pergunta se apaga também a build e o histórico. Se você instalou a extensão `.mcpb`, remova-a no próprio Claude Desktop.

## A partir do código

Requer também Python 3.13 de 64 bits e Git. Os comandos são para o PowerShell, na pasta do projeto.

### 1. Ambiente Python

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --no-deps -r requirements\windows-py313.txt
Set-Content -Encoding ascii .\.venv\Lib\site-packages\exileintegration-src.pth "$PWD\src"
```

A última linha permite usar `python -m exileintegration` de qualquer pasta. Se o caminho da pasta tiver acentos, troque `ascii` por `utf8`; nesse caso o funcionamento não foi testado.

### 2. POE2-MCP

O catálogo vem do [POE2-MCP](https://github.com/HivemindOverlord/poe2-mcp), um projeto separado, sob AGPL-3.0, que não é distribuído aqui. São cerca de 100 MB. O comando baixa o commit `cff04516ea181b0890df363a7e96c9e267ca2a9e` e confere cada arquivo:

```powershell
.\.venv\Scripts\python.exe -m exileintegration.integrations.poe2_mcp.download
```

O ExileIntegration o inicia como processo separado e desliga a atualização automática, o trade e a IA dele.

### 3. Conferir

```powershell
.\.venv\Scripts\python.exe -m exileintegration.diagnostics.environment
```

O comando confere Python, pacotes, WebView2 e cada arquivo do POE2-MCP, sem mudar nada.

### 4. Usar

```powershell
.\.venv\Scripts\python.exe -m exileintegration.desktop
```

Em Configurações, cadastre o cliente de IA. Para fazer isso por comando ou à mão, veja [CLIENTES.md](CLIENTES.md). Leia também [PRIVACIDADE.md](PRIVACIDADE.md).

### 5. Gerar o instalador

Com o [Inno Setup 6](https://jrsoftware.org/isinfo.php):

```powershell
.\.venv\Scripts\python.exe scripts\build_installer.py
```

O resultado fica em `build\`.

## O que fica sem tradução

Os nomes do jogo pertencem à Grinding Gear Games e não são distribuídos com o projeto. Áreas já visitadas aparecem com o nome gravado no seu log. Áreas ainda não visitadas ficam sem nome em português, e a rota da campanha cita chefes e áreas em inglês.
