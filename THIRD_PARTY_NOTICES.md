# Avisos de terceiros

O código do ExileIntegration está sob a licença MIT (`LICENSE`). Os itens abaixo têm licenças e direitos próprios.

## Path of Exile 2 (Grinding Gear Games)

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

Path of Exile e os nomes de áreas, monstros, itens, habilidades e personagens do jogo pertencem à Grinding Gear Games. A licença MIT deste projeto não dá nenhum direito sobre eles. O projeto não inclui arquivos nem tabelas extraídas do jogo; alguns nomes aparecem nos textos da rota da campanha.

## Guia do Exilado

`integrations/game_logs/client_log.py` contém trechos portados de JavaScript/TypeScript para Python de `main/src/host-files/log-watcher.cjs` e `renderer/src/web/background/character-pick.ts`. `campaign_guide.json` contém a rota da campanha de `renderer/public/data/guide.json` e os bônus de `renderer/public/data/campaign-bonuses.json`, reduzidos por `data_sources/guide.py`; o commit de origem está no próprio arquivo. `builds/import_build.py` usa uma expressão de `renderer/src/web/builds/follow/follow-stage.ts`. `builds/pob.py` porta para Python as regras de leitura de `main/src/pob/pob-build-data.cjs` e `main/src/pob/pob-import.cjs`. Nenhum ícone, tradução ou dado que o Guia extraiu do poe2db por script foi copiado.

```
MIT License

Copyright (c) 2026 Guia do Exilado contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## POE2-MCP

O Gateway inicia, como processo separado, uma cópia sem modificações do POE2-MCP (Copyright (C) 2025-2026 Porter Tech LLC, https://github.com/HivemindOverlord/poe2-mcp), sob AGPL-3.0-or-later, e lê os dados de `data/game` dessa cópia. Ela **não vem com este projeto**: ela é baixada do repositório original para o computador de cada pessoa, pelo instalador ou por comando, no commit `cff04516ea181b0890df363a7e96c9e267ca2a9e` (ver `docs/INSTALACAO.md`). `integrations/poe2_mcp/manifest.json` traz só os hashes dos arquivos, para conferir a cópia.

Quem redistribuir essa cópia precisa cumprir a AGPL, com `LICENSE`, `NOTICE` e o código-fonte. Os dados do jogo nela são da Grinding Gear Games.

## Pacotes Python

Vêm de `requirements/windows-py313.txt`, sem modificação. Não estão no código deste projeto, mas o instalador Windows os inclui, com os textos de licença em `python\Lib\site-packages\*.dist-info`. A licença é a declarada por cada pacote.

O `proxy-tools` não traz o texto da licença: é de Jonathan Tushman, sob MIT (o mesmo texto citado acima), e se declara extraído do Werkzeug (Copyright 2007 Pallets, BSD-3-Clause, o texto citado abaixo).

| Pacote | Versão | Licença |
|---|---|---|
| aiohappyeyeballs | 2.7.1 | PSF-2.0 |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT |
| aiosignal | 1.4.0 | Apache 2.0 |
| aiosqlite | 0.22.1 | MIT License |
| annotated-types | 0.8.0 | MIT |
| anthropic | 2.22.0 | Apache-2.0 |
| anyio | 4.16.0 | MIT |
| attrs | 26.1.0 | MIT |
| beautifulsoup4 | 4.15.0 | MIT License |
| bottle | 0.13.5 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.3 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| clr-loader | 0.3.1 | MIT |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| docstring-parser | 0.18.0 | MIT |
| frozenlist | 1.8.0 | Apache-2.0 |
| greenlet | 3.5.6 | MIT AND PSF-2.0 |
| h11 | 0.16.0 | MIT |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.18.1 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| httpx-sse | 0.4.3 | MIT |
| httpx2 | 2.18.1 | BSD-3-Clause |
| idna | 3.22 | BSD-3-Clause |
| jiter | 0.19.0 | MIT |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| lxml | 6.2.1 | BSD-3-Clause |
| mcp | 1.30.0 | MIT |
| multidict | 7.3.0 | Apache-2.0 |
| opentelemetry-api | 1.46.1 | Apache-2.0 |
| propcache | 0.5.4 | Apache-2.0 |
| proxy-tools | 0.1.0 | MIT |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| pydantic-settings | 2.16.4 | MIT |
| pyjwt | 2.15.1 | MIT |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| python-multipart | 0.0.34 | Apache-2.0 |
| pythonnet | 3.2.1 | MIT |
| pywebview | 6.2.1 | BSD-3-Clause |
| pywin32 | 312 | PSF |
| pyyaml | 6.0.5 | MIT |
| referencing | 0.37.0 | MIT |
| rpds-py | 2026.9.1 | MIT |
| sniffio | 1.3.1 | MIT OR Apache-2.0 |
| soupsieve | 4.1.5 | MIT |
| sqlalchemy | 2.1.10 | MIT |
| sse-starlette | 4.0.1 | BSD-3-Clause |
| starlette | 1.10.0 | BSD-3-Clause |
| truststore | 0.10.5 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
| uvicorn | 0.58.0 | BSD-3-Clause |
| watchfiles | 1.3.0 | MIT |
| yarl | 1.25.1 | Apache-2.0 |

A janela é desenhada pelo Microsoft Edge WebView2 Runtime, componente do Windows que não é distribuído com este projeto.

```
Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are
met:

1.  Redistributions of source code must retain the above copyright
    notice, this list of conditions and the following disclaimer.

2.  Redistributions in binary form must reproduce the above copyright
    notice, this list of conditions and the following disclaimer in the
    documentation and/or other materials provided with the distribution.

3.  Neither the name of the copyright holder nor the names of its
    contributors may be used to endorse or promote products derived from
    this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
"AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A
PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT
HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL,
SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED
TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR
PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```

## Python

O instalador Windows inclui o Python 3.13.17 (Python Software Foundation), sem modificação, sob a licença em `python\LICENSE.txt`. Só o arquivo `python313._pth`, que define onde ele procura os módulos, é deste projeto.
