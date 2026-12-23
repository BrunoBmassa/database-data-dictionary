# Mapa de Dados

> **EN:** Python + Tkinter desktop app that documents, column by column, where each database field appears on the system's screen — a screenshot with the field highlighted and a note per column, searchable and shared by the team.

![Coluna `contratos_tb.dias_atraso` documentada: print da tela com o campo destacado, observação e busca pelas colunas já documentadas.](docs/app.png)
<sub>Coluna `contratos_tb.dias_atraso` documentada: print da tela com o campo destacado, observação e busca pelas colunas já documentadas.</sub>


Aplicativo de desktop (Python + Tkinter) que documenta, coluna a coluna, **onde cada campo do banco aparece na tela do sistema**: um print com o campo destacado e uma observação por coluna, consultáveis por busca e compartilhados pelo time.

> Versão anonimizada para portfólio. Servidores, nomes de bancos, logos e cadastros reais foram trocados por exemplos fictícios.

## O problema

Antes de qualquer extração vem a mesma pergunta: *esse campo é o quê, e onde ele fica no sistema?* O nome da coluna raramente responde, e um sistema de cobrança tem milhares delas. A resposta fica na cabeça de quem já mexeu naquela tela. O Mapa de Dados transforma isso em algo consultável: quem descobre, cadastra uma vez, e o time inteiro passa a achar pela busca.

## Funcionalidades

- **Vários bancos**: MySQL/MariaDB e SQL Server (inclusive com autenticação do Windows). Cada banco tem documentação separada, e bancos novos são cadastrados pela própria tela.
- **Estrutura lida do servidor**: tabelas, colunas, tipos e chave primária vêm do `information_schema`, sem planilha intermediária. "Atualizar estrutura" relê o banco, então coluna nova aparece sozinha. A estrutura fica em cache, e o app abre e navega mesmo sem conexão.
- **Print e observação por coluna**: a prévia se ajusta ao espaço da janela, sem nunca ampliar além do tamanho real, e abre em tamanho real com um clique. O ✔ na lista mostra o que já está documentado.
- **Compressão automática dos prints**: o app reduz o print para paleta de 256 cores, o que é visualmente idêntico em captura de tela e deixa o arquivo em torno de 85% menor. Imagem que não é print (foto, gradiente) fica em cores reais.
- **Busca no banco inteiro**: procura ao mesmo tempo em nome de coluna, nome de tabela e texto das observações, inclusive nas colunas ainda sem cadastro. Filtros: todas, só documentadas, só com imagem.
- **Trabalho em equipe**: os cadastros ficam numa pasta de rede. Cada sessão publica um batimento a cada 30 segundos, e o rodapé avisa quem mais está com o app aberto. Locks órfãos são limpos sozinhos.
- **Credencial por pessoa**: a definição dos bancos (servidor, porta, tipo) é do time e fica no `bancos.json` compartilhado. Usuário e senha são de cada um e ficam em `%APPDATA%\MapaDeDados`, com a senha cifrada (Fernet). A pessoa pode escolher não gravar a senha: ela vale só enquanto o app está aberto.
- **Diagnóstico de abertura**: cada abertura grava no log quanto tempo levou antes do Python (descompactação do executável, antivírus) e dentro do app, etapa por etapa.

## Rodar o exemplo

Não precisa de servidor: o exemplo traz a estrutura de três bancos fictícios em cache, com algumas colunas já documentadas.

```powershell
pip install -r requirements.txt
python gerar_exemplo.py      # cria exemplo\ e o pasta_dados.txt apontando para ela
python mapa_dados_app.py
```

Para usar com bancos reais, apague o `pasta_dados.txt` e cadastre os servidores em **Configurar conexões… › Adicionar banco…**, ou copie `bancos.exemplo.json` para `bancos.json` e ajuste.

## Onde cada arquivo mora

| Arquivo | Onde | Por quê |
|---|---|---|
| `mapa_dados.db`, `imagens/`, `.locks/`, `bancos.json`, `logo.png` | pasta do app, ou a apontada por `pasta_dados.txt` | é o trabalho do time, todo mundo vê |
| `conexoes.json`, `chave.key`, `estado.json`, `mapa_dados.log` | `%APPDATA%\MapaDeDados` | credencial e preferência são de cada pessoa |

A chave que decifra a senha nunca fica na pasta de rede: se ficasse ao lado da senha cifrada, qualquer pessoa com acesso à pasta entraria no banco com o login de quem configurou primeiro.

## Estrutura do código

| Módulo | Responsabilidade |
|---|---|
| `mapa_dados_app.py` | Interface: janela principal, conexões, cadastro de banco |
| `banco_local.py` | Cache SQLite: estrutura, cadastros, busca e migração de versões antigas |
| `conexoes_db.py` | Perfis de conexão, senha cifrada, leitura da estrutura em MySQL e SQL Server, mensagens de erro traduzidas |
| `deteccao_concorrencia.py` | Batimento das sessões e aviso de acesso simultâneo |
| `caminhos.py` | Onde cada arquivo mora e checagem da pasta compartilhada |
| `compressao_imagem.py` | Compressão dos prints |
| `logo_handler.py` | Logo opcional (`logo.png` na pasta de dados) |
| `cronometro.py` | Tempo de abertura no log |
| `gerar_exemplo.py` | Pasta de dados fictícia |

## Testes

```powershell
python -m pytest
```

Os testes cobrem o cache local, a busca, a migração de versão, a cifra e a separação das credenciais, a montagem da conexão com o SQL Server, a detecção de sessões, a compressão e o gerador de exemplo. A interface não é testada automaticamente.

## Gerar o executável

```powershell
.\build.bat
```

Gera `dist\MapaDeDados\` (modo pasta, que abre mais rápido que o arquivo único). Coloque um `logo.png` na pasta de dados se quiser a marca no canto da janela.
